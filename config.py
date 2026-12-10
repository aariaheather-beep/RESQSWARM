"""Central configuration for the RESQSWARM emergency response platform."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "resqswarm.db"

APP_TITLE = "RESQSWARM"
APP_TAGLINE = "Intelligence That Moves Relief."
APP_SUBTITLE = "Autonomous Emergency Response & Supply Chain Logistics Swarm"
APP_VERSION = "1.1.0"

DEFAULT_CITY = "Hyderabad, India"
HYDERABAD_CENTER = (17.3850, 78.4867)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

SEVERITY_WEIGHTS = {
    "CRITICAL": 1.0,
    "HIGH": 0.75,
    "MODERATE": 0.5,
    "LOW": 0.25,
}

# Survival demand multipliers per affected person (emergency 48-hour pack)
DEMAND_PER_PERSON = {
    "water_liters": 6,       # 3L/day * 2 days
    "food_kits": 2,          # 1 kit/day * 2 days
    "medical_packs": 0.15,   # ~15% of affected population requires first-aid/meds
    "blankets": 0.5,         # 1 blanket per 2 people
}

THEME_COLORS = {
    "bg_primary": "#0A1120",
    "bg_secondary": "#0F172A",
    "bg_card": "#111C33",
    "border": "#1E293B",
    "accent_blue": "#3B82F6",
    "accent_cyan": "#06B6D4",
    "warning_orange": "#F97316",
    "emergency_red": "#EF4444",
    "success_green": "#22C55E",
    "text_primary": "#F8FAFC",
    "text_muted": "#94A3B8",
}
