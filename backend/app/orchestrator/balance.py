"""Balance Validator (Spec 7.5, 16, NFR-7).

Confirms that, for a given arc, BOTH sides have at least one discoverable
contradiction: an architect-mapped contradiction whose evidence is revealed and
whose statement actually carries the matching key in the generated testimony.
No arc may start without this parity.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models.case import CasePacket
from ..models.enums import CalledBy
from ..models.testimony import Testimony


@dataclass
class BalanceReport:
    ok: bool
    exploitable_by_prosecution: bool
    exploitable_by_defense: bool
    reasons: list[str]


def check_arc_balance(
    packet: CasePacket,
    arc_id: str,
    testimonies: dict[str, Testimony],
    revealed_evidence_ids: set[str],
) -> BalanceReport:
    def discoverable_for(side: CalledBy) -> bool:
        for c in packet.contradiction_map:
            if c.arc_id != arc_id or c.exploitable_by != side:
                continue
            if c.evidence_id not in revealed_evidence_ids:
                continue
            testimony = testimonies.get(c.witness_id)
            if testimony is None:
                continue
            statement = testimony.find(c.statement_index)
            if statement is not None and statement.contradiction_key == c.evidence_id:
                return True
        return False

    by_pros = discoverable_for(CalledBy.prosecution)
    by_def = discoverable_for(CalledBy.defense)

    reasons: list[str] = []
    if not by_pros:
        reasons.append("No discoverable contradiction exploitable by prosecution.")
    if not by_def:
        reasons.append("No discoverable contradiction exploitable by defense.")

    return BalanceReport(
        ok=by_pros and by_def,
        exploitable_by_prosecution=by_pros,
        exploitable_by_defense=by_def,
        reasons=reasons,
    )
