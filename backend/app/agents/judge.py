"""Judge Agent (Spec 9.6, 10, 14, 17.4).

Scores closing arguments with the Section 14 rubric. Successful objections are the
dominant driver (40%). Includes a deterministic scorer used both for stub mode and
as the objection-history-only fallback (Spec 21).
"""

from __future__ import annotations

import json
from typing import Any, Optional

from ..config import Settings
from ..models.enums import JudgeDecision
from ..models.judge import JudgeOutput, ObjectionSummary, PlayerScore
from .base import AgentTrace, LLMClient
from ..graphs.judge_graph import build_judge_graph
from ..prompts import load_prompt, render_prompt

# Section 14 rubric weights (sum to 1.0).
WEIGHTS = {
    "successful_objections": 0.40,
    "evidence_citation_quality": 0.20,
    "closing_argument_strength": 0.20,
    "contradiction_exploitation": 0.10,
    "confidence_remaining_bonus": 0.10,
}


class JudgeAgent:
    PROMPT_NAME = "judge"

    def __init__(self, llm: Optional[LLMClient], settings: Settings) -> None:
        self._llm = llm
        self._settings = settings
        self._graph = build_judge_graph(llm, score_deterministic) if llm is not None else None

    async def score(
        self,
        *,
        arc_id: str,
        players: list[dict[str, Any]],
        starting_confidence: int,
        objection_history: list[dict[str, Any]],
        arguments: dict[str, dict[str, Any]],
        valid_evidence_ids: set[str],
        judge_style: str = "balanced",
    ) -> tuple[JudgeOutput, AgentTrace]:
        deterministic_args = {
            "arc_id": arc_id,
            "players": players,
            "starting_confidence": starting_confidence,
            "objection_history": objection_history,
            "arguments": arguments,
            "valid_evidence_ids": valid_evidence_ids,
        }
        if self._llm is None:
            output = score_deterministic(**deterministic_args, arguments_count=True)
            return output, AgentTrace(agent="judge")

        template, version = load_prompt(self.PROMPT_NAME)
        user = render_prompt(
            template,
            judge_style=judge_style,
            players=json.dumps(players),
            arc_id=arc_id,
            objection_history=json.dumps(objection_history),
            arguments=json.dumps(arguments),
            evidence_pool=json.dumps(sorted(valid_evidence_ids)),
        )
        assert self._graph is not None
        final = await self._graph.ainvoke(
            {
                "system_prompt": "You are the Judge Agent. Output strict JSON only.",
                "user_prompt": user,
                "prompt_version": version,
                "valid_evidence_ids": valid_evidence_ids,
                "player_ids": {p["player_id"] for p in players},
                "deterministic_args": deterministic_args,
                "attempt": 0,
                "max_attempts": 2,
            }
        )
        return final["output"], final["trace"]


def score_deterministic(
    *,
    arc_id: str,
    players: list[dict[str, Any]],
    starting_confidence: int,
    objection_history: list[dict[str, Any]],
    arguments: dict[str, dict[str, Any]],
    valid_evidence_ids: set[str],
    arguments_count: bool = True,
) -> JudgeOutput:
    """Pure scorer. When `arguments_count` is False, ignores closing arguments
    (the Spec 21 judge fallback that scores from objection history alone)."""

    scores: list[PlayerScore] = []
    summaries: list[ObjectionSummary] = []
    citations: list[str] = []
    depleted: list[str] = []

    sustained_evidence: dict[str, set[str]] = {p["player_id"]: set() for p in players}

    for ev in objection_history:
        pid = ev.get("player_id")
        if ev.get("outcome") == "sustained" and ev.get("evidence_id"):
            sustained_evidence.setdefault(pid, set()).add(ev["evidence_id"])

    for player in players:
        pid = player["player_id"]
        sustained = sum(
            1
            for e in objection_history
            if e.get("player_id") == pid and e.get("outcome") == "sustained"
        )
        overruled = sum(
            1
            for e in objection_history
            if e.get("player_id") == pid and e.get("outcome") == "overruled"
        )
        partial = sum(
            1
            for e in objection_history
            if e.get("player_id") == pid and e.get("outcome") == "partial"
        )
        summaries.append(
            ObjectionSummary(
                player_id=pid, sustained=sustained, overruled=overruled, partial=partial
            )
        )

        obj_score = min(100.0, sustained * 50.0 + partial * 15.0)

        arg = arguments.get(pid, {}) if arguments_count else {}
        arg_text = (arg.get("argument_text") or "").strip()
        cites = list(arg.get("evidence_citations") or [])

        # Evidence citation quality: fraction of citations referencing valid evidence.
        if cites:
            valid = sum(1 for c in cites if c.split(":")[0] in valid_evidence_ids)
            cite_score = 100.0 * valid / len(cites)
            citations.extend(cites)
        else:
            cite_score = 0.0

        arg_score = min(100.0, len(arg_text) / 4.0) if arg_text else 0.0

        # Contradiction exploitation: cited evidence that was actually sustained.
        exploited = sum(
            1 for c in cites if c.split(":")[0] in sustained_evidence.get(pid, set())
        )
        exploit_score = min(100.0, exploited * 50.0)

        conf = float(player.get("confidence", 0.0))
        conf_score = max(0.0, min(100.0, 100.0 * conf / max(1, starting_confidence)))
        if conf <= 0:
            depleted.append(pid)

        penalties = overruled * 5.0

        total = (
            WEIGHTS["successful_objections"] * obj_score
            + WEIGHTS["evidence_citation_quality"] * cite_score
            + WEIGHTS["closing_argument_strength"] * arg_score
            + WEIGHTS["contradiction_exploitation"] * exploit_score
            + WEIGHTS["confidence_remaining_bonus"] * conf_score
        )
        total = max(0.0, total - penalties)

        scores.append(
            PlayerScore(
                player_id=pid,
                successful_objections=round(obj_score, 2),
                evidence_citation_quality=round(cite_score, 2),
                closing_argument_strength=round(arg_score, 2),
                contradiction_exploitation=round(exploit_score, 2),
                confidence_remaining_bonus=round(conf_score, 2),
                penalties_incurred=round(penalties, 2),
                total=round(total, 2),
            )
        )

    decision = _decide(players, scores, depleted)

    return JudgeOutput(
        decision=decision,
        scores=scores,
        rationale=_rationale(scores, summaries, depleted),
        objection_summary=summaries,
        citations=citations,
        confidence=0.8,
    )


def _player_label(players: list[dict[str, Any]], player_id: str) -> JudgeDecision:
    # Map first player -> player_1, second -> player_2 by list order.
    for idx, p in enumerate(players):
        if p["player_id"] == player_id:
            return JudgeDecision.player_1 if idx == 0 else JudgeDecision.player_2
    return JudgeDecision.no_decision


def _decide(
    players: list[dict[str, Any]],
    scores: list[PlayerScore],
    depleted: list[str],
) -> JudgeDecision:
    # Confidence depletion is decisive (Spec 7.4 / 17.4).
    if len(depleted) == 1:
        winner = next(p["player_id"] for p in players if p["player_id"] not in depleted)
        return _player_label(players, winner)
    if len(depleted) >= 2:
        return JudgeDecision.draw

    if len(scores) < 2:
        return JudgeDecision.no_decision
    top = max(scores, key=lambda s: s.total)
    others = [s for s in scores if s.player_id != top.player_id]
    if others and abs(top.total - others[0].total) < 1e-6:
        return JudgeDecision.draw
    return _player_label(players, top.player_id)


def _rationale(
    scores: list[PlayerScore],
    summaries: list[ObjectionSummary],
    depleted: list[str],
) -> str:
    parts = []
    for s, summ in zip(scores, summaries):
        parts.append(
            f"{s.player_id}: {summ.sustained} sustained / {summ.overruled} overruled, "
            f"total {s.total}."
        )
    if depleted:
        parts.append(f"Confidence depleted for: {', '.join(depleted)}.")
    return " ".join(parts)
