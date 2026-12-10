"""Hyderabad flood disaster simulation controller."""

from pathlib import Path
from typing import Any, Dict

from agents.coordinator_agent import CoordinatorAgent, CoordinatorReport
from config import DB_PATH
import database as db


def trigger_hyderabad_flood_scenario(
    rainfall_mm_h: float = 45.0,
    block_musi_bridge: bool = True,
    block_begumpet_underpass: bool = True,
    reset_baseline: bool = True,
    force_simulated_weather: bool = True,
    db_path: Path = DB_PATH,
) -> CoordinatorReport:
    """Reset/configure Hyderabad flood scenario in SQLite and execute the 6-agent swarm."""
    if reset_baseline:
        db.seed_database(db_path=db_path, reset=True)

    if block_musi_bridge:
        db.update_road_status(
            "RD-01",
            "FLOODED_BLOCKED",
            "Musi River overflow (1.4m waterlogging on bridge approach)",
            db_path=db_path,
        )
    else:
        db.update_road_status(
            "RD-01",
            "CONGESTED",
            "Musi River receding; single-lane emergency access open",
            db_path=db_path,
        )

    if block_begumpet_underpass:
        db.update_road_status(
            "RD-04",
            "FLOODED_BLOCKED",
            "Begumpet underpass submerged (1.1m); impassable for trucks",
            db_path=db_path,
        )
    else:
        db.update_road_status(
            "RD-04",
            "OPEN",
            "Underpass pumped clear; normal transit restored",
            db_path=db_path,
        )

    coordinator = CoordinatorAgent(db_path=db_path)
    return coordinator.run_swarm(
        force_simulated_weather=force_simulated_weather,
        simulated_rainfall_override=rainfall_mm_h if force_simulated_weather else None,
    )


def get_simulation_summary(db_path: Path = DB_PATH) -> Dict[str, Any]:
    """Return quick counts for current simulation state."""
    incidents = db.fetch_incidents(db_path=db_path)
    roads = db.fetch_roads(db_path=db_path)
    plans = db.fetch_delivery_plans(db_path=db_path)
    vehicles = db.fetch_vehicles(db_path=db_path)
    return {
        "total_incidents": len(incidents),
        "open_incidents": sum(1 for i in incidents if i["status"] == "OPEN"),
        "blocked_roads": sum(1 for r in roads if r["status"] == "FLOODED_BLOCKED"),
        "pending_plans": sum(1 for p in plans if p["status"] == "PENDING_APPROVAL"),
        "dispatched_plans": sum(1 for p in plans if p["status"] == "DISPATCHED"),
        "available_vehicles": sum(1 for v in vehicles if v["status"] == "AVAILABLE"),
    }
