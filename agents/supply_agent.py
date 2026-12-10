"""Supply Chain Agent — evaluates warehouse inventory coverage and flags stock shortages."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List

from agents.demand_agent import CommunityDemand


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


@dataclass
class SupplierMatch:
    supplier_id: str
    supplier_name: str
    coverage_pct: float
    can_fully_supply: bool
    available_for_order: Dict[str, int]
    shortfalls: Dict[str, int]
    execution_status: str = "COMPLETED"
    timestamp_utc: str = field(default_factory=_utc_now)
    decision_explanation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SupplyAgent:
    """Matches community demand against available warehouse stock."""

    name = "Supply Chain Agent"

    def evaluate_for_demand(
        self,
        demand: CommunityDemand,
        remaining_inventory: Dict[str, Dict[str, int]],
        suppliers_meta: Dict[str, Dict[str, Any]],
    ) -> List[SupplierMatch]:
        now = _utc_now()
        matches: List[SupplierMatch] = []
        total_required = max(demand.total_units, 1)

        for sup_id, stock in remaining_inventory.items():
            meta = suppliers_meta.get(sup_id, {})
            if meta.get("status", "OPERATIONAL") != "OPERATIONAL":
                continue

            allocatable: Dict[str, int] = {}
            shortfalls: Dict[str, int] = {}
            fulfilled_units = 0

            for item, req_qty in demand.required_items.items():
                avail = max(int(stock.get(item, 0)), 0)
                take = min(req_qty, avail)
                allocatable[item] = take
                fulfilled_units += take
                if take < req_qty:
                    shortfalls[item] = req_qty - take

            if fulfilled_units == 0:
                continue

            coverage = round((fulfilled_units / total_required) * 100.0, 1)
            can_full = len(shortfalls) == 0
            sup_name = meta.get("name", sup_id)
            explanation = (
                f"{sup_name} covers {coverage}% ({fulfilled_units:,}/{total_required:,} units) "
                f"for {demand.community_name}"
                + (". Full stock available." if can_full else f"; shortfalls in {', '.join(shortfalls.keys())}.")
            )
            matches.append(
                SupplierMatch(
                    supplier_id=sup_id,
                    supplier_name=sup_name,
                    coverage_pct=coverage,
                    can_fully_supply=can_full,
                    available_for_order=allocatable,
                    shortfalls=shortfalls,
                    execution_status="COMPLETED",
                    timestamp_utc=now,
                    decision_explanation=explanation,
                )
            )

        matches.sort(key=lambda m: (m.can_fully_supply, m.coverage_pct), reverse=True)
        return matches
