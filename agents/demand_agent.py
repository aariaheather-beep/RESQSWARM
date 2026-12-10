"""Emergency Demand Agent — calculates itemized survival needs, triage priority, and explanations."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from math import ceil
from typing import Any, Dict, List

from config import DEMAND_PER_PERSON
from utils.scoring import compute_priority_score


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


@dataclass
class CommunityDemand:
    incident_id: str
    community_id: str
    community_name: str
    zone: str
    severity: str
    affected_population: int
    water_isolated: bool
    required_items: Dict[str, int]
    total_units: int
    priority_score: float
    flood_depth_m: float = 0.0
    execution_status: str = "COMPLETED"
    timestamp_utc: str = field(default_factory=_utc_now)
    decision_explanation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class DemandAgent:
    """Computes supply requirements and emergency priority for open incidents."""

    name = "Emergency Demand Agent"

    def evaluate(
        self,
        incidents: List[Dict[str, Any]],
        weather_multiplier: float = 1.0,
    ) -> List[CommunityDemand]:
        now = _utc_now()
        demands: List[CommunityDemand] = []
        for inc in incidents:
            if inc.get("status") != "OPEN":
                continue

            pop = max(int(inc.get("affected_population", 0)), 0)
            severity = str(inc.get("severity", "MODERATE")).upper()
            hours_elapsed = float(inc.get("hours_elapsed", 2.0))
            flood_depth_m = float(inc.get("flood_depth_m", 0.0))
            sev_factor = 1.15 if severity == "CRITICAL" else (1.0 if severity == "HIGH" else 0.85)

            required_items = {
                "water_liters": int(ceil(pop * DEMAND_PER_PERSON["water_liters"] * sev_factor)),
                "food_kits": int(ceil(pop * DEMAND_PER_PERSON["food_kits"] * sev_factor)),
                "medical_packs": int(ceil(pop * DEMAND_PER_PERSON["medical_packs"] * sev_factor)),
                "blankets": int(ceil(pop * DEMAND_PER_PERSON["blankets"] * sev_factor)),
            }
            total_units = sum(required_items.values())
            priority = compute_priority_score(
                severity=severity,
                affected_population=pop,
                hours_elapsed=hours_elapsed,
                weather_multiplier=weather_multiplier,
            )
            explanation = (
                f"Calculated 48h survival load for {pop:,} impacted residents at {inc['community_name']} "
                f"(severity={severity}, factor={sev_factor}x, weather_mult={weather_multiplier}x) -> "
                f"{total_units:,} total units; priority {priority}/100."
            )

            demands.append(
                CommunityDemand(
                    incident_id=inc["id"],
                    community_id=inc["community_id"],
                    community_name=inc["community_name"],
                    zone=inc["zone"],
                    severity=severity,
                    affected_population=pop,
                    water_isolated=bool(inc.get("water_isolated", 0)),
                    required_items=required_items,
                    total_units=total_units,
                    priority_score=priority,
                    flood_depth_m=flood_depth_m,
                    execution_status="COMPLETED",
                    timestamp_utc=now,
                    decision_explanation=explanation,
                )
            )

        demands.sort(key=lambda d: d.priority_score, reverse=True)
        return demands
