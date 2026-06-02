"""Validation pipeline (Spec 18).

Pure functions returning a ValidationResult. The orchestrator decides how to react
(regenerate, repair, or fall back). Schema validation itself is handled by Pydantic
at parse time; these checks cover the game-specific invariants.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models.case import CasePacket
from ..models.enums import CalledBy
from ..models.judge import JudgeOutput
from ..models.testimony import Testimony
from .moderation import content_violations


@dataclass
class ValidationResult:
    ok: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    balance_check: dict[str, bool] | None = None

    def fail(self, msg: str) -> "ValidationResult":
        self.ok = False
        self.errors.append(msg)
        return self


def validate_case_packet(packet: CasePacket) -> ValidationResult:
    result = ValidationResult()
    evidence_ids = {e.id for e in packet.evidence}

    if not packet.arc_plan:
        result.fail("Case packet has no arcs.")
    if not packet.cast:
        result.fail("Case packet has no cast.")

    # Contradiction map integrity: every referenced evidence id must exist.
    for entry in packet.contradiction_map:
        if entry.evidence_id not in evidence_ids:
            result.fail(
                f"Contradiction map references unknown evidence '{entry.evidence_id}'."
            )

    # Per-arc parity: each arc must have a contradiction for each side.
    for arc in packet.arc_plan:
        arc_entries = [c for c in packet.contradiction_map if c.arc_id == arc.arc_id]
        by_def = any(c.exploitable_by == CalledBy.defense for c in arc_entries)
        by_pros = any(c.exploitable_by == CalledBy.prosecution for c in arc_entries)
        if not (by_def and by_pros):
            result.fail(
                f"Arc '{arc.arc_id}' lacks a discoverable contradiction for both sides "
                f"(defense={by_def}, prosecution={by_pros})."
            )

    for violation in content_violations(packet.premise + " " + packet.title):
        result.fail(f"Content policy violation in case packet: {violation}")

    return result


def validate_testimony(
    testimony: Testimony,
    revealed_evidence_ids: set[str],
    knowledge_scope: list[str] | None = None,
) -> ValidationResult:
    result = ValidationResult()

    if not testimony.statements:
        result.fail("Testimony has no statements.")

    top_level_indices = [s.index for s in testimony.statements]
    if len(top_level_indices) != len(set(top_level_indices)):
        result.fail("Testimony has duplicate statement indices.")

    def _walk(statements):
        for s in statements:
            # Contradiction map integrity: keys must point at revealed evidence.
            if s.contradiction_key and s.contradiction_key not in revealed_evidence_ids:
                result.fail(
                    f"Statement {s.index} references evidence "
                    f"'{s.contradiction_key}' that is not revealed."
                )
            for violation in content_violations(s.text):
                result.fail(f"Content policy violation in statement {s.index}: {violation}")
            if s.adds_statement is not None:
                _walk([s.adds_statement])

    _walk(testimony.statements)

    result.balance_check = {
        "exploitable_by_prosecution": testimony.balance_check.exploitable_by_prosecution,
        "exploitable_by_defense": testimony.balance_check.exploitable_by_defense,
    }
    return result


def validate_judge_output(
    output: JudgeOutput, valid_evidence_ids: set[str], player_ids: set[str]
) -> ValidationResult:
    result = ValidationResult()

    if {s.player_id for s in output.scores} != player_ids:
        result.fail("Judge scores do not cover exactly the match players.")

    for s in output.scores:
        for name, value in [
            ("successful_objections", s.successful_objections),
            ("evidence_citation_quality", s.evidence_citation_quality),
            ("closing_argument_strength", s.closing_argument_strength),
            ("contradiction_exploitation", s.contradiction_exploitation),
            ("confidence_remaining_bonus", s.confidence_remaining_bonus),
        ]:
            if not (0.0 <= value <= 100.0):
                result.fail(f"Score '{name}' for {s.player_id} out of range: {value}")

    for citation in output.citations:
        ev_id = citation.split(":")[0]
        if ev_id not in valid_evidence_ids:
            result.warnings.append(f"Judge cited unknown evidence '{ev_id}'.")

    return result
