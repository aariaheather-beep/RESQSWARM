"""Weather Intelligence Agent — evaluates weather observations, disruption risk, and event probability."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional
import requests

from config import HYDERABAD_CENTER, OPEN_METEO_URL
from data.seed_data import SIMULATED_WEATHER_FALLBACK
from utils.scoring import compute_event_occurrence_probability


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


@dataclass
class WeatherReport:
    city: str
    temperature_c: float
    rainfall_mm_h: float
    wind_speed_kmh: float
    condition: str
    risk_level: str
    risk_multiplier: float
    requires_flood_capable_fleet: bool
    advisory: str
    data_source: str
    execution_status: str = "COMPLETED"
    timestamp_utc: str = field(default_factory=_utc_now)
    decision_explanation: str = ""
    event_probability: Dict[str, Any] = field(default_factory=dict)
    error_detail: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _classify_weather_risk(rainfall_mm_h: float, wind_speed_kmh: float) -> Dict[str, Any]:
    """Translate rainfall and wind readings into operational flood risk."""
    if rainfall_mm_h >= 30.0 or wind_speed_kmh >= 45.0:
        return {
            "risk_level": "SEVERE",
            "risk_multiplier": 1.25,
            "requires_flood_capable_fleet": True,
            "advisory": "Severe flood conditions. Restrict dispatch to high-clearance/4x4 vehicles on elevated routes.",
        }
    if rainfall_mm_h >= 12.0 or wind_speed_kmh >= 30.0:
        return {
            "risk_level": "HIGH",
            "risk_multiplier": 1.15,
            "requires_flood_capable_fleet": True,
            "advisory": "Heavy rainfall active. Prioritize flood-capable vehicles and avoid low-lying underpasses.",
        }
    if rainfall_mm_h >= 2.5 or wind_speed_kmh >= 18.0:
        return {
            "risk_level": "MODERATE",
            "risk_multiplier": 1.05,
            "requires_flood_capable_fleet": False,
            "advisory": "Moderate rain/wind. Monitor drainage corridors for localized ponding.",
        }
    return {
        "risk_level": "LOW",
        "risk_multiplier": 1.0,
        "requires_flood_capable_fleet": False,
        "advisory": "Weather benign; standard logistics corridors operational unless road hazards persist.",
    }


def _describe_wmo_code(code: int) -> str:
    if code in (95, 96, 99):
        return "Thunderstorm / Heavy Squall"
    if code in (63, 65, 81, 82):
        return "Moderate to Heavy Rain"
    if code in (51, 53, 55, 61, 80):
        return "Light Rain / Drizzle"
    if code in (1, 2, 3):
        return "Partly Cloudy / Overcast"
    return "Clear / Fair"


class WeatherAgent:
    """Evaluates live or simulated meteorological conditions for Hyderabad."""

    name = "Weather Intelligence Agent"

    def evaluate(
        self,
        force_simulated: bool = False,
        simulated_rainfall_override: Optional[float] = None,
        lat: float = HYDERABAD_CENTER[0],
        lon: float = HYDERABAD_CENTER[1],
    ) -> WeatherReport:
        now = _utc_now()
        api_error: Optional[str] = None

        if not force_simulated:
            try:
                resp = requests.get(
                    OPEN_METEO_URL,
                    params={
                        "latitude": lat,
                        "longitude": lon,
                        "current": "temperature_2m,precipitation,rain,wind_speed_10m,weather_code",
                        "timezone": "Asia/Kolkata",
                    },
                    timeout=4,
                )
                resp.raise_for_status()
                current = resp.json().get("current", {})
                rainfall = float(current.get("rain", current.get("precipitation", 0.0)) or 0.0)
                wind = float(current.get("wind_speed_10m", 0.0) or 0.0)
                temp = float(current.get("temperature_2m", 27.0) or 27.0)
                code = int(current.get("weather_code", 0) or 0)

                risk = _classify_weather_risk(rainfall, wind)
                prob = compute_event_occurrence_probability(
                    rainfall_mm_h=rainfall,
                    wind_speed_kmh=wind,
                    severity="HIGH" if risk["risk_level"] in ("HIGH", "SEVERE") else "LOW",
                )
                explanation = (
                    f"Analysed live Open-Meteo telemetry ({rainfall:.1f} mm/h rain, {wind:.1f} km/h wind); "
                    f"classified disruption risk as {risk['risk_level']} (multiplier {risk['risk_multiplier']}x)."
                )
                return WeatherReport(
                    city="Hyderabad, India",
                    temperature_c=round(temp, 1),
                    rainfall_mm_h=round(rainfall, 1),
                    wind_speed_kmh=round(wind, 1),
                    condition=_describe_wmo_code(code),
                    risk_level=risk["risk_level"],
                    risk_multiplier=risk["risk_multiplier"],
                    requires_flood_capable_fleet=risk["requires_flood_capable_fleet"],
                    advisory=risk["advisory"],
                    data_source="LIVE_API (Open-Meteo)",
                    execution_status="COMPLETED",
                    timestamp_utc=now,
                    decision_explanation=explanation,
                    event_probability=prob,
                    error_detail=None,
                )
            except Exception as exc:
                api_error = f"Open-Meteo unavailable ({type(exc).__name__}); switched to simulated flood fallback."

        sim = dict(SIMULATED_WEATHER_FALLBACK)
        rainfall = (
            float(simulated_rainfall_override)
            if simulated_rainfall_override is not None
            else float(sim["rainfall_mm_h"])
        )
        wind = float(sim["wind_speed_kmh"])
        risk = _classify_weather_risk(rainfall, wind)
        source_label = (
            "SIMULATED_SCENARIO (User Flood Override)"
            if force_simulated
            else "SIMULATED_FALLBACK (Open-Meteo Unreachable)"
        )
        prob = compute_event_occurrence_probability(
            rainfall_mm_h=rainfall,
            wind_speed_kmh=wind,
            flood_depth_m=1.0,
            severity="CRITICAL" if risk["risk_level"] == "SEVERE" else "HIGH",
        )
        explanation = (
            f"Evaluated simulated monsoon telemetry ({rainfall:.1f} mm/h rain, {wind:.1f} km/h wind); "
            f"assigned {risk['risk_level']} flood risk and {prob['flood_surge_probability_pct']}% secondary surge probability."
        )
        return WeatherReport(
            city=sim["city"],
            temperature_c=float(sim["temperature_c"]),
            rainfall_mm_h=round(rainfall, 1),
            wind_speed_kmh=wind,
            condition=sim["condition"],
            risk_level=risk["risk_level"],
            risk_multiplier=risk["risk_multiplier"],
            requires_flood_capable_fleet=risk["requires_flood_capable_fleet"],
            advisory=risk["advisory"],
            data_source=source_label,
            execution_status="COMPLETED_FALLBACK" if api_error else "COMPLETED",
            timestamp_utc=now,
            decision_explanation=explanation,
            event_probability=prob,
            error_detail=api_error,
        )
