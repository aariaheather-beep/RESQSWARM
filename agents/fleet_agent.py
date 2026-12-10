"""Fleet Allocation Agent — assigns available vehicles respecting capacity and flood clearance."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


@dataclass
class VehicleAssignment:
    vehicle_id: str
    vehicle_name: str
    vehicle_type: str
    home_supplier_id: str
    capacity_units: int
    assigned_units: int
    utilization_pct: float
    speed_kmh: float
    flood_capable: bool
    repositioned_from_other_hub: bool
    execution_status: str = "COMPLETED"
    timestamp_utc: str = field(default_factory=_utc_now)
    decision_explanation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class FleetAgent:
    """Matches available vehicles to relief orders with capacity and flood checks."""

    name = "Fleet Allocation Agent"

    def assign_vehicle(
        self,
        preferred_supplier_id: str,
        required_units: int,
        require_flood_capable: bool,
        available_vehicles: List[Dict[str, Any]],
    ) -> Optional[VehicleAssignment]:
        """Pick the best-fitting available vehicle; cap load to vehicle capacity if needed."""
        now = _utc_now()
        eligible = [
            v
            for v in available_vehicles
            if v.get("status") == "AVAILABLE"
            and (not require_flood_capable or bool(v.get("flood_capable", 0)))
        ]
        if not eligible:
            return None

        def rank_key(v: Dict[str, Any]) -> tuple:
            same_hub = 0 if v["home_supplier_id"] == preferred_supplier_id else 1
            cap = int(v["capacity_units"])
            fits_full = 0 if cap >= required_units else 1
            waste_or_deficit = (cap - required_units) if cap >= required_units else (required_units - cap)
            return (same_hub, fits_full, waste_or_deficit)

        eligible.sort(key=rank_key)
        chosen = eligible[0]
        cap = int(chosen["capacity_units"])
        assigned_units = min(required_units, cap)
        utilization = round((assigned_units / max(cap, 1)) * 100.0, 1)
        repositioned = chosen["home_supplier_id"] != preferred_supplier_id
        explanation = (
            f"Assigned {chosen['name']} ({chosen['vehicle_type']}, cap={cap:,}, "
            f"flood_capable={bool(chosen['flood_capable'])}) at {utilization}% load"
            + (f" — repositioned from {chosen['home_supplier_id']}." if repositioned else f" from {preferred_supplier_id}.")
        )

        return VehicleAssignment(
            vehicle_id=chosen["id"],
            vehicle_name=chosen["name"],
            vehicle_type=chosen["vehicle_type"],
            home_supplier_id=chosen["home_supplier_id"],
            capacity_units=cap,
            assigned_units=assigned_units,
            utilization_pct=utilization,
            speed_kmh=float(chosen["speed_kmh"]),
            flood_capable=bool(chosen["flood_capable"]),
            repositioned_from_other_hub=repositioned,
            execution_status="COMPLETED",
            timestamp_utc=now,
            decision_explanation=explanation,
        )
