"""Witness Agent (Spec 9.4, 10, 17.2, 17.3).

Consumes the contradictions the Case Architect assigned to this witness and embeds
them into a numbered statement list. Also handles PRESS responses. The
contradiction keys, press text, and added statements are server-side only.
"""

from __future__ import annotations

import json
from typing import Optional

from ..config import Settings
from ..models.case import ContradictionMapEntry, EvidenceItem, WitnessProfile
from ..models.enums import CalledBy, PersonaState
from ..models.testimony import BalanceCheck, PressResponse, Statement, Testimony
from .base import AgentTrace, LLMClient
from ..graphs.witness_graph import (
    build_witness_press_graph,
    build_witness_testimony_graph,
)
from ..prompts import load_prompt, render_prompt

WITNESS_TESTIMONY_SYSTEM_PROMPT = """SYSTEM ROLE: Witness Agent

GOAL: Generate testimony as an ordered list of 5-8 discrete numbered statements.
Embed the contradictions specified below in a believable, subtle way.

RULES:
- Return strict JSON matching the testimony shape. No prose outside JSON.
- Each statement is a complete, standalone sentence the witness would say.
- For each contradiction you are given (statement target + evidence_id), set that
  statement's "contradiction_key" to the evidence_id. The falsehood must be embedded
  in a specific detail (time, location, name, quantity) and sound plausible, not
  obviously false.
- Statements without a contradiction must have "contradiction_key": null.
- Mark "pressable": true on statements where pressing yields useful color.
- "press_text" is what the witness says if pressed: it deepens suspicion without
  naming the contradicting evidence.
- Optionally set "adds_statement" to a new statement object that appears only if
  the witness is pressed on that statement.
- Never claim knowledge outside knowledge_scope. Never reference hidden evidence.
- Maintain persona and truth_style throughout.

OUTPUT JSON SHAPE:
{
  "witness_id": str,
  "arc_id": str,
  "persona_state": "calm|nervous|shaken|hostile",
  "statements": [{
    "index": 1, "text": str, "pressable": true,
    "contradiction_key": "e2" | null,
    "press_text": str | null,
    "adds_statement": null | {"index": "2a", "text": str, "pressable": false,
      "contradiction_key": null, "press_text": null, "adds_statement": null}
  }]
}"""

_BASE_LINES = [
    "I arrived at the location shortly before everything happened.",
    "I was at the office until exactly 9 PM that evening.",
    "I did not handle any of the disputed materials myself.",
    "There were three boxes moved out of the storeroom, no more.",
    "I spoke only with the manager, and to no one else.",
    "After that, I went straight home and stayed there all night.",
]


class WitnessAgent:
    TESTIMONY_PROMPT = "witness_testimony"
    PRESS_PROMPT = "witness_press"

    def __init__(self, llm: Optional[LLMClient], settings: Settings) -> None:
        self._llm = llm
        self._settings = settings
        if llm is not None:
            self._testimony_graph = build_witness_testimony_graph(llm, self)
            self._press_graph = build_witness_press_graph(llm, self)
        else:
            self._testimony_graph = None
            self._press_graph = None

    # --- Testimony generation ---

    async def generate_testimony(
        self,
        profile: WitnessProfile,
        arc_id: str,
        contradictions: list[ContradictionMapEntry],
        revealed_evidence: list[EvidenceItem],
        difficulty: str = "medium",
        known_case_facts: str = "",
    ) -> tuple[Testimony, AgentTrace]:
        if self._llm is None:
            return (
                self._stub_testimony(profile, arc_id, contradictions),
                AgentTrace(agent="witness_testimony"),
            )

        template, version = load_prompt(self.TESTIMONY_PROMPT)
        user = render_prompt(
            template,
            arc_id=arc_id,
            difficulty=difficulty,
            witness_profile=profile.model_dump_json(),
            known_case_facts=known_case_facts,
            required_contradictions=json.dumps(
                [
                    {
                        "statement_index": c.statement_index,
                        "evidence_id": c.evidence_id,
                        "description": c.description,
                    }
                    for c in contradictions
                ]
            ),
            revealed_evidence=json.dumps(
                [{"id": e.id, "type": e.type, "summary": e.summary} for e in revealed_evidence]
            ),
        )
        assert self._testimony_graph is not None
        final = await self._testimony_graph.ainvoke(
            {
                "system_prompt": WITNESS_TESTIMONY_SYSTEM_PROMPT,
                "user_prompt": user,
                "prompt_version": version,
                "profile": profile,
                "arc_id": arc_id,
                "contradictions": contradictions,
                "revealed_ids": {e.id for e in revealed_evidence},
                "attempt": 0,
                "max_attempts": 2,
            }
        )
        testimony = final.get("testimony")
        trace = final.get("trace") or AgentTrace(agent="witness_testimony")
        if testimony is None:
            testimony = self._stub_testimony(profile, arc_id, contradictions)
            trace.fallback = True
        return testimony, trace

    def _stub_testimony(
        self,
        profile: WitnessProfile,
        arc_id: str,
        contradictions: list[ContradictionMapEntry],
    ) -> Testimony:
        statements: list[Statement] = []
        for i, line in enumerate(_BASE_LINES, start=1):
            statements.append(
                Statement(
                    index=str(i),
                    text=line,
                    pressable=True,
                    press_text=f"I am certain about that — {line.lower()}",
                )
            )
        # Last statement spawns a follow-up when pressed (dynamic addition).
        statements[-1].adds_statement = Statement(
            index=f"{len(statements)}a",
            text="Well — now that you press me, I did step out briefly.",
            pressable=False,
            contradiction_key=None,
            press_text=None,
        )

        testimony = Testimony(
            witness_id=profile.character_id,
            arc_id=arc_id,
            statements=statements,
            persona_state=PersonaState(profile.persona.temperament)
            if profile.persona.temperament in PersonaState._value2member_map_
            else PersonaState.calm,
        )
        self._apply_required_keys(testimony, contradictions)
        testimony.balance_check = self._compute_balance(contradictions)
        return testimony

    @staticmethod
    def _normalize_statement_indices(testimony: Testimony) -> None:
        """Renumber top-level statements 1..n in list order.

        LLMs often repeat index=1 on every statement, which breaks UI selection and
        contradiction lookup. Architect statement_index values refer to position in
        this ordered list, not the model's index field.
        """
        for i, statement in enumerate(testimony.statements, start=1):
            statement.index = str(i)

    @staticmethod
    def _apply_required_keys(
        testimony: Testimony, contradictions: list[ContradictionMapEntry]
    ) -> None:
        """Ensure the statements carry exactly the contradiction keys the architect assigned."""
        for c in contradictions:
            stmt = testimony.find(c.statement_index)
            if stmt is not None:
                stmt.contradiction_key = c.evidence_id

    @staticmethod
    def _compute_balance(contradictions: list[ContradictionMapEntry]) -> BalanceCheck:
        return BalanceCheck(
            exploitable_by_prosecution=any(
                c.exploitable_by == CalledBy.prosecution for c in contradictions
            ),
            exploitable_by_defense=any(
                c.exploitable_by == CalledBy.defense for c in contradictions
            ),
        )

    # --- Press ---

    async def press(
        self,
        profile: WitnessProfile,
        statement: Statement,
        persona_state: PersonaState,
    ) -> tuple[PressResponse, AgentTrace]:
        if self._llm is None:
            return (
                self._stub_press(statement, persona_state),
                AgentTrace(agent="witness_press"),
            )

        template, version = load_prompt(self.PRESS_PROMPT)
        user = render_prompt(
            template,
            witness_profile=profile.model_dump_json(),
            pressed_statement=json.dumps({"index": statement.index, "text": statement.text}),
            configured_new_statement=(
                statement.adds_statement.model_dump_json()
                if statement.adds_statement
                else "null"
            ),
            persona_state=persona_state.value,
        )
        assert self._press_graph is not None
        final = await self._press_graph.ainvoke(
            {
                "system_prompt": "You are a Witness Agent. Output strict JSON only.",
                "user_prompt": user,
                "prompt_version": version,
                "profile": profile,
                "statement": statement,
                "persona_state": persona_state,
                "attempt": 0,
                "max_attempts": 2,
            }
        )
        return final["response"], final["trace"]

    def _stub_press(self, statement: Statement, persona_state: PersonaState) -> PressResponse:
        escalated = (
            PersonaState.nervous if persona_state == PersonaState.calm else persona_state
        )
        return PressResponse(
            press_text=statement.press_text
            or "I have already told you everything I remember about that.",
            new_statement=statement.adds_statement,
            witness_state=escalated,
            heightened_suspicion=statement.contradiction_key is not None,
        )
