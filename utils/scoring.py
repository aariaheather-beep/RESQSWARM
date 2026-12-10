"""Emergency priority, distance, and route risk scoring helpers."""

from math import asin, cos, radians, sin, sqrt
from typing import Any, Dict

from config import SEVERITY_WEIGHTS


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in kilometers between two coordinates."""
    earth_radius_km = 6371.0
    d_lat = radians(lat2 - lat1)
    d_lon = radians(lon2 - lon1)
    a = (
        sin(d_lat / 2) ** 2
        + cos(radians(lat1)) * cos(radians(lat2)) * sin(d_lon / 2) ** 2
    )
    return round(2 * earth_radius_km * asin(sqrt(a)), 2)


def compute_priority_score(
    severity: str,
    affected_population: int,
    hours_elapsed: float = 2.0,
    weather_multiplier: float = 1.0,
) -> float:
    """Return a 0-100 emergency priority score for incident triage."""
    sev_weight = SEVERITY_WEIGHTS.get(severity.upper(), 0.5)
    pop_factor = min(affected_population / 5000.0, 1.0)
    urgency_factor = min(max(hours_elapsed, 0.5) / 12.0, 1.0)

    raw_score = (sev_weight * 55.0) + (pop_factor * 30.0) + (urgency_factor * 15.0)
    adjusted = raw_score * weather_multiplier
    return round(min(adjusted, 100.0), 1)


def compute_route_score(
    distance_km: float,
    road_status: str,
    weather_risk_level: str,
) -> Dict[str, object]:
    """Evaluate route safety and effective travel cost."""
    status = road_status.upper()
    if status == "FLOODED_BLOCKED":
        return {
            "usable": False,
            "effective_cost": float("inf"),
            "safety_label": "BLOCKED",
        }

    congestion_factor = 1.0 if status == "OPEN" else 1.45
    weather_penalty = {
        "LOW": 1.0,
        "MODERATE": 1.15,
        "HIGH": 1.35,
        "SEVERE": 1.6,
    }.get(weather_risk_level.upper(), 1.1)

    effective_cost = round(distance_km * congestion_factor * weather_penalty, 2)
    safety_label = "SAFE" if status == "OPEN" else "CAUTION"
    return {
        "usable": True,
        "effective_cost": effective_cost,
        "safety_label": safety_label,
    }


def compute_event_occurrence_probability(
    rainfall_mm_h: float,
    wind_speed_kmh: float,
    flood_depth_m: float = 0.0,
    water_isolated: bool = False,
    blocked_corridors: int = 0,
    total_corridors: int = 1,
    supply_coverage_pct: float = 100.0,
    severity: str = "MODERATE",
) -> Dict[str, Any]:
    """Estimate near-term (6-24h) disaster escalation probabilities using a transparent heuristic model."""
    # 1. Flood Surge Probability (driven by rainfall, existing water depth, severity)
    rain_component = min((rainfall_mm_h / 60.0) * 52.0, 52.0)
    depth_component = min((flood_depth_m / 2.0) * 30.0, 30.0)
    sev_bonus = {"CRITICAL": 14.0, "HIGH": 10.0, "MODERATE": 5.0, "LOW": 1.0}.get(
        severity.upper(), 5.0
    )
    flood_prob = round(min(max(rain_component + depth_component + sev_bonus, 4.0), 98.0), 1)

    # 2. Road Disruption Probability (driven by rainfall, wind, existing corridor blockages)
    blocked_ratio = blocked_corridors / max(total_corridors, 1)
    wind_component = min((wind_speed_kmh / 65.0) * 25.0, 25.0)
    road_prob = round(
        min(
            max(
                (rainfall_mm_h / 70.0) * 35.0
                + wind_component
                + blocked_ratio * 32.0
                + (8.0 if water_isolated else 0.0),
                5.0,
            ),
            97.0,
        ),
        1,
    )

    # 3. 24h Supply Shortage Probability (driven by unmet demand gap & isolation)
    unmet_gap = max(0.0, 100.0 - supply_coverage_pct)
    shortage_prob = round(
        min(
            max(
                unmet_gap * 0.72
                + (18.0 if water_isolated else 4.0)
                + (blocked_corridors * 6.0),
                3.0,
            ),
            96.0,
        ),
        1,
    )

    overall_prob = round(
        min(0.45 * flood_prob + 0.30 * road_prob + 0.25 * shortage_prob, 98.0), 1
    )

    if overall_prob >= 75.0:
        risk_band = "IMMINENT"
    elif overall_prob >= 55.0:
        risk_band = "LIKELY"
    elif overall_prob >= 30.0:
        risk_band = "ELEVATED"
    else:
        risk_band = "LOW"

    drivers: list[str] = []
    if rainfall_mm_h >= 25.0:
        drivers.append(f"Heavy rainfall ({rainfall_mm_h:.1f} mm/h)")
    if flood_depth_m >= 0.75:
        drivers.append(f"Standing floodwater ({flood_depth_m:.2f} m)")
    if blocked_corridors > 0:
        drivers.append(f"{blocked_corridors}/{total_corridors} access corridor(s) blocked")
    if supply_coverage_pct < 100.0:
        drivers.append(f"Partial stock coverage ({supply_coverage_pct:.1f}%)")
    if wind_speed_kmh >= 30.0:
        drivers.append(f"High gusts ({wind_speed_kmh:.1f} km/h)")
    if not drivers:
        drivers.append("Baseline meteorological and corridor exposure")

    return {
        "flood_surge_probability_pct": flood_prob,
        "road_disruption_probability_pct": road_prob,
        "supply_shortage_probability_pct": shortage_prob,
        "overall_escalation_probability_pct": overall_prob,
        "risk_band": risk_band,
        "key_drivers": drivers,
        "methodology_note": (
            "Heuristic forecast index combining rainfall, wind, standing flood depth, "
            "blocked corridors, and stock coverage (simulated operational estimate)."
        ),
    }
