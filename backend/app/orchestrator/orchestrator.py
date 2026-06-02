"""Match Orchestrator (Spec 9.2, 13).

The deterministic control plane. Sequences agent calls, validates outputs, updates
the authoritative ledger, resolves PRESS/OBJECT actions, and advances the state
machine. AI agents generate content; the orchestrator resolves gameplay.

Interactive (REST) adaptation of the Section 13 loop:
  - An arc has two witnesses. The prosecution witness is cross-examined by the
    defense player; the defense witness by the prosecution player.
  - A player ends their cross-examination by submitting their closing argument.
  - After both witnesses are examined (both arguments in), the Judge scores the arc.
"""

from __future__ import annotations

import json
import uuid
from typing import Optional

from ..agents.base import AgentTrace, LLMClient, LLMError
from ..agents.case_architect import CaseArchitectAgent, required_contradictions
from ..agents.judge import JudgeAgent, score_deterministic
from ..agents.witness import WitnessAgent
from ..config import Settings
from ..graphs.match_graph import build_match_graph
from ..models.api import ActionRequest, ArgumentRequest, CreateMatchRequest
from ..models.case import CasePacket, EvidenceItem
from ..models.enums import (
    ActionType,
    CalledBy,
    EvidenceLifecycle,
    MatchState,
    MatchStatus,
    PersonaState,
    PlayerRole,
)
from ..models.ledger import ArgumentSubmission, CaseLedger, Player, Settings as MatchSettings
from ..models.objection import ObjectionResolution
from ..models.testimony import PressResponse, Statement, Testimony
from ..store.repository import MatchRepository
from ..telemetry.tracing import Tracer
from . import balance, scoring
from .resolution import resolve_objection
from .state_machine import IllegalTransition, can_transition
from ..validation import pipeline


class OrchestratorError(Exception):
    pass


class Forbidden(OrchestratorError):
    pass


class Conflict(OrchestratorError):
    pass


class NotFound(OrchestratorError):
    pass


class Orchestrator:
    def __init__(
        self,
        repository: MatchRepository,
        settings: Settings,
        llm: Optional[LLMClient],
    ) -> None:
        self._repo = repository
        self._settings = settings
        self._tracer = Tracer(repository)
        self._architect = CaseArchitectAgent(llm, settings)
        self._witness = WitnessAgent(llm, settings)
        self._judge = JudgeAgent(llm, settings)
        self._match_graph = build_match_graph(self)

    # ---- helpers ----

    async def _load(self, match_id: str) -> CaseLedger:
        ledger = await self._repo.get(match_id)
        if ledger is None:
            raise NotFound(f"Match '{match_id}' not found.")
        return ledger

    def _set_state(self, ledger: CaseLedger, target: MatchState) -> None:
        if not can_transition(ledger.state, target):
            raise IllegalTransition(f"{ledger.state.value} -> {target.value}")
        ledger.state = target

    def _authorize(self, ledger: CaseLedger, player_id: str, token: Optional[str]) -> Player:
        player = ledger.player(player_id)
        if player is None:
            raise Forbidden("Unknown player.")
        if token is not None and player.token != token:
            raise Forbidden("Invalid player token.")
        return player

    @staticmethod
    def _opposing_player(ledger: CaseLedger, called_by: CalledBy) -> Player:
        role = PlayerRole.defense if called_by == CalledBy.prosecution else PlayerRole.prosecution
        player = ledger.player_by_role(role)
        assert player is not None
        return player

    # ---- match creation ----

    async def create_match(self, req: CreateMatchRequest) -> CaseLedger:
        match_id = uuid.uuid4().hex[:12]
        start_conf = scoring.starting_confidence(req.difficulty)
        settings = MatchSettings(
            theme=req.theme,
            difficulty=req.difficulty,
            max_arcs=req.max_arcs,
            judge_style=req.judge_style,
            starting_confidence=start_conf,
        )
        players = [
            Player(
                player_id="p1",
                role=PlayerRole.prosecution,
                confidence=float(start_conf),
                token=uuid.uuid4().hex,
            ),
            Player(
                player_id="p2",
                role=PlayerRole.defense,
                confidence=float(start_conf),
                token=uuid.uuid4().hex,
            ),
        ]
        ledger = CaseLedger(
            match_id=match_id,
            status=MatchStatus.created,
            state=MatchState.CREATED,
            settings=settings,
            players=players,
        )
        ledger.add_transcript("match_created")
        await self._repo.save(ledger)
        await self._tracer.state_change(match_id, None, ledger.state.value)
        return ledger

    # ---- start: generate + validate case, begin first arc ----

    async def start_match(self, match_id: str) -> CaseLedger:
        ledger = await self._load(match_id)
        if ledger.state != MatchState.CREATED:
            raise Conflict("Match already started.")
        # The match graph drives case generation + the first arc; the architect
        # subgraph itself self-heals (retry + stub fallback, Spec 21).
        await self._run_match_graph(ledger, "start")
        await self._repo.save(ledger)
        return ledger

    async def _run_match_graph(self, ledger: CaseLedger, command: str) -> None:
        """Invoke the macro lifecycle graph against the in-memory ledger. The graph
        mutates the ledger in place; persistence stays with the caller."""
        await self._match_graph.ainvoke(
            {
                "ledger": ledger,
                "command": command,
                "arc_index": ledger.runtime.current_arc_index,
            }
        )

    async def _generate_case(self, ledger: CaseLedger) -> None:
        packet, trace = await self._architect.generate(ledger.settings)
        await self._tracer.agent_call(
            ledger.match_id, None, trace, "fallback" if trace.fallback else "pass"
        )
        ledger.case_packet = packet
        ledger.status = MatchStatus.active
        self._set_state(ledger, MatchState.CASE_GENERATED)
        ledger.add_transcript("case_generated", title=packet.title)
        await self._tracer.state_change(ledger.match_id, None, ledger.state.value)

    # ---- arc lifecycle ----

    def _reveal_arc_evidence(self, ledger: CaseLedger, arc_id: str) -> list[EvidenceItem]:
        assert ledger.case_packet is not None
        existing = {e.id for e in ledger.ledger.evidence_pool}
        for ev in ledger.case_packet.evidence:
            should_reveal = ev.reveal_arc is None or ev.reveal_arc == arc_id or (
                ev.reveal_arc and ev.reveal_arc < arc_id
            )
            if should_reveal and ev.id not in existing:
                revealed = ev.model_copy(update={"lifecycle": EvidenceLifecycle.revealed})
                ledger.ledger.evidence_pool.append(revealed)
                existing.add(ev.id)
        return ledger.ledger.evidence_pool

    async def _begin_arc(self, ledger: CaseLedger, arc_index: int) -> None:
        assert ledger.case_packet is not None
        ledger.runtime.current_arc_index = arc_index
        arc = ledger.current_arc()
        if arc is None:
            await self._complete_match(ledger)
            return

        self._set_state(ledger, MatchState.ARC_ACTIVE)
        scoring.reset_confidence_for_arc(ledger)
        revealed = self._reveal_arc_evidence(ledger, arc.arc_id)
        revealed_ids = {e.id for e in revealed}

        self._set_state(ledger, MatchState.TESTIMONY_DELIVERY)

        # Generate + balance-validate testimony for both witnesses.
        testimonies: dict[str, Testimony] = {}
        for witness_id in arc.witness_ids:
            testimony = await self._generate_validated_testimony(
                ledger, arc.arc_id, witness_id, revealed_ids
            )
            testimonies[witness_id] = testimony
            ledger.runtime.testimonies[ledger.testimony_key(arc.arc_id, witness_id)] = testimony
            ledger.runtime.witness_states[witness_id] = testimony.persona_state

        report = balance.check_arc_balance(
            ledger.case_packet, arc.arc_id, testimonies, revealed_ids
        )
        ledger.add_transcript(
            "arc_started",
            arc_id=arc.arc_id,
            balance_ok=report.ok,
        )

        # Begin cross-examination of the first witness.
        ledger.runtime.current_witness_index = 0
        ledger.runtime.arc_open = True
        self._activate_witness(ledger, arc.arc_id, 0)

    def _activate_witness(self, ledger: CaseLedger, arc_id: str, witness_index: int) -> None:
        assert ledger.case_packet is not None
        arc = ledger.current_arc()
        assert arc is not None
        witness_id = arc.witness_ids[witness_index]
        profile = ledger.case_packet.witness_profile(witness_id)
        assert profile is not None
        active = self._opposing_player(ledger, profile.called_by)
        ledger.runtime.active_player_id = active.player_id
        if ledger.state != MatchState.CROSS_EXAMINATION:
            self._set_state(ledger, MatchState.CROSS_EXAMINATION)
        ledger.add_transcript(
            "cross_examination_begin",
            arc_id=arc_id,
            witness_id=witness_id,
            active_player_id=active.player_id,
        )

    async def _generate_validated_testimony(
        self, ledger: CaseLedger, arc_id: str, witness_id: str, revealed_ids: set[str]
    ) -> Testimony:
        assert ledger.case_packet is not None
        profile = ledger.case_packet.witness_profile(witness_id)
        assert profile is not None
        contradictions = required_contradictions(ledger.case_packet, arc_id, witness_id)
        revealed_evidence = [
            e for e in ledger.ledger.evidence_pool if e.id in revealed_ids
        ]
        packet = ledger.case_packet
        arc_entry = next((a for a in packet.arc_plan if a.arc_id == arc_id), None)
        known_case_facts = json.dumps(
            {
                "title": packet.title,
                "premise": packet.premise,
                "tone": packet.tone,
                "arc_id": arc_id,
                "arc_focus": arc_entry.focus if arc_entry else "",
            }
        )

        # The witness subgraph validates, retries, and falls back to a deterministic
        # stub with guaranteed-valid contradiction keys (Spec 21).
        testimony, trace = await self._witness.generate_testimony(
            profile,
            arc_id,
            contradictions,
            revealed_evidence,
            difficulty=ledger.settings.difficulty.value,
            known_case_facts=known_case_facts,
        )
        await self._tracer.agent_call(
            ledger.match_id, arc_id, trace, "fallback" if trace.fallback else "pass"
        )
        return testimony

    # ---- player actions ----

    async def get_testimony_view(
        self, match_id: str, arc_id: str, witness_id: str
    ) -> list[Statement]:
        ledger = await self._load(match_id)
        key = ledger.testimony_key(arc_id, witness_id)
        testimony = ledger.runtime.testimonies.get(key)
        if testimony is None:
            raise NotFound("Testimony not available.")
        WitnessAgent._normalize_statement_indices(testimony)
        return testimony.statements

    def _current_witness(self, ledger: CaseLedger) -> tuple[str, str, Testimony]:
        arc = ledger.current_arc()
        if arc is None or not ledger.runtime.arc_open:
            raise Conflict("No active cross-examination.")
        witness_id = arc.witness_ids[ledger.runtime.current_witness_index]
        testimony = ledger.runtime.testimonies[ledger.testimony_key(arc.arc_id, witness_id)]
        return arc.arc_id, witness_id, testimony

    async def handle_action(
        self, match_id: str, req: ActionRequest, token: Optional[str]
    ) -> dict:
        ledger = await self._load(match_id)
        self._authorize_active(ledger, req.player_id, token)
        arc_id, witness_id, testimony = self._current_witness(ledger)

        if req.action_type == ActionType.press:
            response = await self._do_press(ledger, arc_id, witness_id, testimony, req)
            await self._repo.save(ledger)
            return response
        else:
            response = await self._do_object(ledger, arc_id, witness_id, testimony, req)
            await self._repo.save(ledger)
            return response

    def _authorize_active(self, ledger: CaseLedger, player_id: str, token: Optional[str]) -> None:
        self._authorize_token(ledger, player_id, token)
        if ledger.runtime.active_player_id != player_id:
            raise Forbidden("It is not your turn to cross-examine.")

    def _authorize_token(self, ledger: CaseLedger, player_id: str, token: Optional[str]) -> Player:
        player = ledger.player(player_id)
        if player is None:
            raise Forbidden("Unknown player.")
        if token is not None and player.token != token:
            raise Forbidden("Invalid player token.")
        return player

    async def _do_press(
        self,
        ledger: CaseLedger,
        arc_id: str,
        witness_id: str,
        testimony: Testimony,
        req: ActionRequest,
    ) -> dict:
        if req.statement_index is None:
            raise Conflict("statement_index is required for press.")
        statement = testimony.find(req.statement_index)
        if statement is None:
            raise Conflict(f"Statement '{req.statement_index}' not found.")

        self._set_state(ledger, MatchState.PRESS_RESPONSE)
        profile = ledger.case_packet.witness_profile(witness_id)
        persona = ledger.runtime.witness_states.get(witness_id, PersonaState.calm)
        response, trace = await self._witness.press(profile, statement, persona)
        await self._tracer.agent_call(
            ledger.match_id, arc_id, trace, "fallback" if trace.fallback else "pass"
        )

        new_statement_view = None
        if response.new_statement is not None and testimony.find(response.new_statement.index) is None:
            response.new_statement.unlocked = True
            testimony.statements.append(response.new_statement)
            new_statement_view = {
                "index": response.new_statement.index,
                "text": response.new_statement.text,
            }

        ledger.runtime.witness_states[witness_id] = response.witness_state
        ledger.ledger.claims_made.append(
            {"arc_id": arc_id, "witness_id": witness_id, "pressed": statement.index}
        )
        ledger.add_transcript(
            "press",
            arc_id=arc_id,
            witness_id=witness_id,
            statement_index=statement.index,
            heightened_suspicion=response.heightened_suspicion,
        )
        self._set_state(ledger, MatchState.CROSS_EXAMINATION)

        return {
            "press_text": response.press_text,
            "new_statement": new_statement_view,
            "witness_state": response.witness_state.value,
        }

    async def _do_object(
        self,
        ledger: CaseLedger,
        arc_id: str,
        witness_id: str,
        testimony: Testimony,
        req: ActionRequest,
    ) -> dict:
        if req.statement_index is None or req.evidence_id is None:
            raise Conflict("statement_index and evidence_id are required for object.")
        revealed_ids = {e.id for e in ledger.ledger.evidence_pool}
        if req.evidence_id not in revealed_ids:
            raise Conflict("That evidence has not been revealed.")

        self._set_state(ledger, MatchState.OBJECT_PENDING)
        resolution = resolve_objection(
            testimony, req.statement_index, req.evidence_id, ledger.settings.difficulty
        )
        scoring.apply_resolution(
            ledger, req.player_id, arc_id, req.statement_index, req.evidence_id, resolution
        )

        if resolution.outcome.value == "sustained":
            ledger.runtime.witness_states[witness_id] = PersonaState.shaken
            self._mark_contradiction_revealed(ledger, arc_id, witness_id, req)
            self._maybe_unlock_after_sustained(ledger, testimony, resolution)

        await self._tracer.objection(
            ledger.match_id,
            arc_id,
            player_id=req.player_id,
            statement_index=req.statement_index,
            evidence_id=req.evidence_id,
            outcome=resolution.outcome.value,
            confidence_delta=resolution.confidence_delta,
            points_awarded=resolution.points_awarded,
        )
        ledger.add_transcript(
            "objection",
            arc_id=arc_id,
            player_id=req.player_id,
            witness_id=witness_id,
            statement_index=req.statement_index,
            evidence_id=req.evidence_id,
            outcome=resolution.outcome.value,
            points_awarded=resolution.points_awarded,
            confidence_delta=resolution.confidence_delta,
        )

        player = ledger.player(req.player_id)
        confidence_remaining = player.confidence if player else 0.0

        # Confidence depletion -> automatic end of this player's cross-examination.
        if confidence_remaining <= 0:
            self._set_state(ledger, MatchState.CONFIDENCE_DEPLETED)
            ledger.add_transcript("confidence_depleted", arc_id=arc_id, player_id=req.player_id)
            await self._end_cross_examination(ledger, arc_id, depleted=True)
        else:
            self._set_state(ledger, MatchState.CROSS_EXAMINATION)

        return {
            "outcome": resolution.outcome.value,
            "reason": resolution.reason,
            "confidence_remaining": confidence_remaining,
            "points_awarded": resolution.points_awarded,
            "new_statements_unlocked": resolution.new_statements_unlocked,
            "evidence_revealed": resolution.evidence_revealed,
        }

    def _mark_contradiction_revealed(
        self, ledger: CaseLedger, arc_id: str, witness_id: str, req: ActionRequest
    ) -> None:
        ledger.ledger.contradictions_revealed.append(
            {
                "arc_id": arc_id,
                "witness_id": witness_id,
                "statement_index": req.statement_index,
                "evidence_id": req.evidence_id,
            }
        )

    def _maybe_unlock_after_sustained(
        self, ledger: CaseLedger, testimony: Testimony, resolution: ObjectionResolution
    ) -> None:
        # Reveal the next not-yet-revealed evidence item for this arc, escalating drama.
        assert ledger.case_packet is not None
        revealed_ids = {e.id for e in ledger.ledger.evidence_pool}
        for ev in ledger.case_packet.evidence:
            if ev.id not in revealed_ids:
                revealed = ev.model_copy(update={"lifecycle": EvidenceLifecycle.revealed})
                ledger.ledger.evidence_pool.append(revealed)
                resolution.evidence_revealed = ev.id
                break

    # ---- closing argument + arc resolution ----

    async def submit_argument(
        self, match_id: str, req: ArgumentRequest, token: Optional[str]
    ) -> dict:
        ledger = await self._load(match_id)
        self._authorize_token(ledger, req.player_id, token)
        arc = ledger.current_arc()
        if arc is None or not ledger.runtime.arc_open:
            raise Conflict("No active arc to argue.")
        if ledger.runtime.active_player_id != req.player_id:
            raise Forbidden("Only the active cross-examining player may proceed.")

        ledger.runtime.arguments.setdefault(arc.arc_id, {})[req.player_id] = ArgumentSubmission(
            player_id=req.player_id,
            argument_text=req.argument_text,
            evidence_citations=req.evidence_citations,
        )
        ledger.add_transcript("argument_submitted", arc_id=arc.arc_id, player_id=req.player_id)

        await self._end_cross_examination(ledger, arc.arc_id, depleted=False)
        await self._repo.save(ledger)
        return {"received": True}

    async def _end_cross_examination(
        self, ledger: CaseLedger, arc_id: str, depleted: bool
    ) -> None:
        arc = ledger.current_arc()
        assert arc is not None

        # Ensure the depleted player has at least an empty argument recorded.
        if depleted:
            active = ledger.runtime.active_player_id
            args = ledger.runtime.arguments.setdefault(arc_id, {})
            if active and active not in args:
                args[active] = ArgumentSubmission(player_id=active, argument_text="")

        if ledger.runtime.current_witness_index == 0:
            # Move to the second witness, switching the active player.
            ledger.runtime.current_witness_index = 1
            if ledger.state == MatchState.CONFIDENCE_DEPLETED:
                # Reopen cross-examination for the next witness/player.
                ledger.state = MatchState.CROSS_EXAMINATION
            self._activate_witness(ledger, arc_id, 1)
        else:
            # Hand off to the macro graph: score this arc, then advance or complete.
            await self._run_match_graph(ledger, "resolve_arc")

    async def _score_arc(self, ledger: CaseLedger, arc_id: str) -> None:
        assert ledger.case_packet is not None
        self._set_state(ledger, MatchState.ARGUMENT_REVIEW)

        objection_history = [
            e.payload
            for e in ledger.transcript
            if e.kind == "objection" and e.arc_id == arc_id
        ]
        arguments = {
            pid: {"argument_text": sub.argument_text, "evidence_citations": sub.evidence_citations}
            for pid, sub in ledger.runtime.arguments.get(arc_id, {}).items()
        }
        valid_evidence_ids = {e.id for e in ledger.ledger.evidence_pool}
        players = [
            {"player_id": p.player_id, "role": p.role.value, "confidence": p.confidence}
            for p in ledger.players
        ]

        try:
            output, trace = await self._judge.score(
                arc_id=arc_id,
                players=players,
                starting_confidence=ledger.settings.starting_confidence,
                objection_history=objection_history,
                arguments=arguments,
                valid_evidence_ids=valid_evidence_ids,
                judge_style=ledger.settings.judge_style.value,
            )
            result = pipeline.validate_judge_output(
                output, valid_evidence_ids, {p.player_id for p in ledger.players}
            )
            if not result.ok:
                raise OrchestratorError("; ".join(result.errors))
            await self._tracer.agent_call(ledger.match_id, arc_id, trace, "pass")
        except (LLMError, OrchestratorError):
            # Fallback: score from objection history alone (Spec 21).
            output = score_deterministic(
                arc_id=arc_id,
                players=players,
                starting_confidence=ledger.settings.starting_confidence,
                objection_history=objection_history,
                arguments=arguments,
                valid_evidence_ids=valid_evidence_ids,
                arguments_count=False,
            )
            await self._tracer.agent_call(
                ledger.match_id, arc_id, AgentTrace(agent="judge", fallback=True), "fallback"
            )

        ledger.runtime.arc_results[arc_id] = output
        for s in output.scores:
            ledger.ledger.score_events.append(
                scoring.ScoreEvent(
                    player_id=s.player_id, arc_id=arc_id, kind="arc_score", points=s.total
                )
            )
        ledger.runtime.arc_open = False
        self._set_state(ledger, MatchState.ARC_RESOLVED)
        ledger.add_transcript("arc_resolved", arc_id=arc_id, decision=output.decision.value)

    async def _complete_match(self, ledger: CaseLedger) -> None:
        self._set_state(ledger, MatchState.MATCH_COMPLETE)
        ledger.status = MatchStatus.completed
        ledger.runtime.active_player_id = None
        ledger.add_transcript("match_complete")
        await self._tracer.state_change(ledger.match_id, None, ledger.state.value)

    async def get_match(self, match_id: str) -> CaseLedger:
        return await self._load(match_id)
