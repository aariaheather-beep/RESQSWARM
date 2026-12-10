"""Route Intelligence Agent — screens road hazards, rejects flooded links, and ranks corridors."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List

from utils.scoring import compute_route_score


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


@dataclass
class RouteEvaluation:
    road_id: str
    road_name: str
    from_id: str
    to_id: str
    distance_km: float
    status: str
    usable: bool
    safety_label: str
    effective_cost: float
    hazard_reason: str
    waypoints: List[List[float]]
    execution_status: str = "COMPLETED"
    timestamp_utc: str = field(default_factory=_utc_now)
    decision_explanation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class RouteAgent:
    """Evaluates road network corridors and excludes flooded/blocked roads."""

    name = "Route Intelligence Agent"

    def evaluate_corridors(
        self,
        roads: List[Dict[str, Any]],
        weather_risk_level: str,
    ) -> Dict[str, Any]:
        now = _utc_now()
        safe_routes: List[RouteEvaluation] = []
        rejected_routes: List[RouteEvaluation] = []

        for r in roads:
            scored = compute_route_score(
                distance_km=float(r["distance_km"]),
                road_status=str(r["status"]),
                weather_risk_level=weather_risk_level,
            )
            usable = bool(scored["usable"])
            reason = str(r.get("hazard_reason", ""))
            explanation = (
                f"APPROVED ({scored['safety_label']}): {r['name']} ({r['distance_km']} km, cost={scored['effective_cost']})."
                if usable
                else f"REJECTED ({r['status']}): {r['name']} excluded — {reason}."
            )
            ev = RouteEvaluation(
                road_id=r["id"],
                road_name=r["name"],
                from_id=r["from_id"],
                to_id=r["to_id"],
                distance_km=float(r["distance_km"]),
                status=str(r["status"]).upper(),
                usable=usable,
                safety_label=str(scored["safety_label"]),
                effective_cost=float(scored["effective_cost"]),
                hazard_reason=reason,
                waypoints=r["waypoints"],
                execution_status="COMPLETED",
                timestamp_utc=now,
                decision_explanation=explanation,
            )
            if usable:
                safe_routes.append(ev)
            else:
                rejected_routes.append(ev)

        safe_routes.sort(key=lambda x: x.effective_cost)
        return {
            "safe_routes": safe_routes,
            "rejected_routes": rejected_routes,
        }

    def best_route(
        self,
        safe_routes: List[RouteEvaluation],
        supplier_id: str,
        community_id: str,
    ) -> RouteEvaluation | None:
        candidates = [
            r for r in safe_routes if r.from_id == supplier_id and r.to_id == community_id
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda r: r.effective_cost)
        return candidates[0]
