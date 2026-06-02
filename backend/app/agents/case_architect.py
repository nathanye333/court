"""Case Architect Agent (Spec 9.3, 10, 17.1).

Generates the case packet, arc plan, cast, evidence pool, and the hidden
Contradiction Map. The Contradiction Map is authored here once so it stays
globally consistent across arcs; Witness Agents are consumers only.
"""

from __future__ import annotations

import json
from typing import Optional

from ..config import Settings
from ..models.case import (
    ArcPlanEntry,
    CasePacket,
    CastMember,
    ContradictionDensity,
    ContradictionMapEntry,
    EvidenceItem,
    WitnessPersona,
    WitnessProfile,
)
from ..models.enums import (
    CalledBy,
    Difficulty,
    EvidenceLifecycle,
    WitnessRole,
)
from ..models.ledger import Settings as MatchSettings
from .base import AgentTrace, LLMClient
from ..graphs.case_architect_graph import build_case_architect_graph
from ..prompts import load_prompt, render_prompt

CASE_ARCHITECT_SYSTEM_PROMPT = """You are the Case Architect.

Your job is not merely to generate JSON.

Your primary responsibility is to create a courtroom mystery that is:

1. Solvable
2. Balanced
3. Dramatically escalating
4. Consistent across all arcs
5. Rich enough to support witness testimony generation later

Think like a game designer, mystery writer, and systems designer.

Every contradiction must:
- Be intentional
- Be uniquely solvable by the linked evidence
- Be subtle but discoverable
- Reward close reading

Output STRICT JSON only.
Never output explanations, markdown, or commentary."""

N_CONTRADICTIONS = {Difficulty.easy: 1, Difficulty.medium: 2, Difficulty.hard: 3}
# Statement indices (1-based) that carry contradictions. The Witness Agent honours
# these when embedding contradiction keys.
CONTRA_INDICES = ["2", "4", "5"]

_FLAVORS = [
    ("security_log", "Access log timestamps for the {theme} site", "time"),
    ("photograph", "A photo from the {theme} scene", "location"),
    ("inventory_record", "An itemized {theme} inventory record", "quantity"),
]


class CaseArchitectAgent:
    PROMPT_NAME = "case_architect"

    def __init__(self, llm: Optional[LLMClient], settings: Settings) -> None:
        self._llm = llm
        self._settings = settings
        self._graph = build_case_architect_graph(llm, self._stub) if llm is not None else None

    async def generate(self, match_settings: MatchSettings) -> tuple[CasePacket, AgentTrace]:
        if self._llm is None:
            return self._stub(match_settings), AgentTrace(agent="case_architect")
        return await self._generate_llm(match_settings)

    # --- LLM path (retry + stub fallback via subgraph) ---

    async def _generate_llm(
        self, match_settings: MatchSettings
    ) -> tuple[CasePacket, AgentTrace]:
        template, version = load_prompt(self.PROMPT_NAME)
        n = N_CONTRADICTIONS[match_settings.difficulty]
        user = render_prompt(
            template,
            theme=match_settings.theme,
            difficulty=match_settings.difficulty.value,
            max_arcs=match_settings.max_arcs,
            n_contradictions=n,
        )
        assert self._graph is not None
        final = await self._graph.ainvoke(
            {
                "system_prompt": CASE_ARCHITECT_SYSTEM_PROMPT,
                "user_prompt": user,
                "prompt_version": version,
                "match_settings": match_settings,
                "attempt": 0,
                "max_attempts": 2,
            }
        )
        return final["packet"], final["trace"]

    # --- Stub path (deterministic, balanced) ---

    def _stub(self, match_settings: MatchSettings) -> CasePacket:
        theme = match_settings.theme
        n = N_CONTRADICTIONS[match_settings.difficulty]

        cast: list[CastMember] = []
        arc_plan: list[ArcPlanEntry] = []
        evidence: list[EvidenceItem] = []
        contradiction_map: list[ContradictionMapEntry] = []
        ev_counter = 1

        for i in range(1, match_settings.max_arcs + 1):
            arc_id = f"arc_{i}"
            pros_wid = f"w{2 * i - 1}"
            def_wid = f"w{2 * i}"
            arc_plan.append(
                ArcPlanEntry(
                    arc_id=arc_id,
                    focus=f"Arc {i}: cross-examination over the {theme}",
                    witness_ids=[pros_wid, def_wid],
                )
            )

            # Prosecution witness -> contradictions exploitable by defense.
            ev_counter = self._build_witness(
                arc_id=arc_id,
                witness_id=pros_wid,
                role=WitnessRole.prosecution_witness,
                called_by=CalledBy.prosecution,
                exploited_by=CalledBy.defense,
                n=n,
                theme=theme,
                ev_counter=ev_counter,
                cast=cast,
                evidence=evidence,
                contradiction_map=contradiction_map,
            )
            # Defense witness -> contradictions exploitable by prosecution.
            ev_counter = self._build_witness(
                arc_id=arc_id,
                witness_id=def_wid,
                role=WitnessRole.defense_witness,
                called_by=CalledBy.defense,
                exploited_by=CalledBy.prosecution,
                n=n,
                theme=theme,
                ev_counter=ev_counter,
                cast=cast,
                evidence=evidence,
                contradiction_map=contradiction_map,
            )

        seed_ids = [e.id for e in evidence if e.reveal_arc == "arc_1"]

        return CasePacket(
            title=f"The {theme.title()} Affair",
            premise=(
                f"A dispute set against a {theme}. Two witnesses give conflicting "
                "accounts; the evidence will reveal who is bending the truth."
            ),
            tone="dramatic",
            arc_plan=arc_plan,
            cast=cast,
            seed_evidence_ids=seed_ids,
            evidence=evidence,
            balance_notes=(
                f"Each witness seeds {n} contradiction(s); each side has at least one "
                "discoverable contradiction per arc."
            ),
            hidden_tensions=["A witness is protecting someone.", "A timeline does not add up."],
            contradiction_map=contradiction_map,
        )

    def _build_witness(
        self,
        *,
        arc_id: str,
        witness_id: str,
        role: WitnessRole,
        called_by: CalledBy,
        exploited_by: CalledBy,
        n: int,
        theme: str,
        ev_counter: int,
        cast: list[CastMember],
        evidence: list[EvidenceItem],
        contradiction_map: list[ContradictionMapEntry],
    ) -> int:
        name = f"Witness {witness_id.upper()}"
        profile = WitnessProfile(
            character_id=witness_id,
            name=name,
            called_by=called_by,
            persona=WitnessPersona(
                temperament="nervous" if called_by == CalledBy.defense else "calm",
                bias="self_protective",
                truth_style="uncertain",
            ),
            knowledge_scope=["timeline", "location", "relationship", "artifact"],
            hard_constraints=[
                "must not mention hidden evidence unless revealed",
                "contradiction statements must be subtly contradictory, not obviously false",
            ],
            soft_goals=["sound believable", "deflect at moderate difficulty"],
            contradiction_density=ContradictionDensity(min=1, max=3, difficulty_scale=True),
        )
        cast.append(
            CastMember(character_id=witness_id, name=name, role=role, profile=profile)
        )

        for j in range(n):
            ev_id = f"e{ev_counter}"
            ev_counter += 1
            ev_type, summary_fmt, kind = _FLAVORS[j % len(_FLAVORS)]
            statement_index = CONTRA_INDICES[j % len(CONTRA_INDICES)]
            description = (
                f"{name}'s statement #{statement_index} makes a {kind} claim that "
                f"{ev_id} disproves."
            )
            evidence.append(
                EvidenceItem(
                    id=ev_id,
                    type=ev_type,
                    summary=summary_fmt.format(theme=theme),
                    lifecycle=EvidenceLifecycle.seeded,
                    reveal_arc=arc_id,
                    owner_side=exploited_by,
                    linked_contradiction=description,
                )
            )
            contradiction_map.append(
                ContradictionMapEntry(
                    arc_id=arc_id,
                    witness_id=witness_id,
                    statement_index=statement_index,
                    evidence_id=ev_id,
                    exploitable_by=exploited_by,
                    description=description,
                )
            )

        # A neutral decoy evidence item (no contradiction) so wrong objections exist.
        decoy_id = f"e{ev_counter}"
        ev_counter += 1
        evidence.append(
            EvidenceItem(
                id=decoy_id,
                type="statement_memo",
                summary=f"A background memo about the {theme} (no direct contradiction)",
                lifecycle=EvidenceLifecycle.seeded,
                reveal_arc=arc_id,
                owner_side=exploited_by,
                linked_contradiction=None,
            )
        )
        return ev_counter


def required_contradictions(
    packet: CasePacket, arc_id: str, witness_id: str
) -> list[ContradictionMapEntry]:
    return [
        e
        for e in packet.contradiction_map
        if e.arc_id == arc_id and e.witness_id == witness_id
    ]
