"""SQLite persistence layer for RESQSWARM."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, Iterator, List, Optional

from config import DB_PATH
from data.seed_data import COMMUNITIES, DEFAULT_INCIDENTS, ROADS, SUPPLIERS, VEHICLES


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


@contextmanager
def get_connection(db_path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection configured with row factory and foreign keys."""
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path = DB_PATH) -> None:
    """Create database tables if they do not exist and seed initial data if empty."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS communities (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                zone TEXT NOT NULL,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                population_affected INTEGER NOT NULL,
                severity TEXT NOT NULL,
                flood_depth_m REAL NOT NULL,
                water_isolated INTEGER NOT NULL DEFAULT 0,
                notes TEXT
            );

            CREATE TABLE IF NOT EXISTS incidents (
                id TEXT PRIMARY KEY,
                community_id TEXT NOT NULL,
                incident_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                affected_population INTEGER NOT NULL,
                hours_elapsed REAL NOT NULL DEFAULT 2.0,
                status TEXT NOT NULL DEFAULT 'OPEN',
                description TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (community_id) REFERENCES communities(id)
            );

            CREATE TABLE IF NOT EXISTS suppliers (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                zone TEXT NOT NULL,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPERATIONAL'
            );

            CREATE TABLE IF NOT EXISTS inventory (
                supplier_id TEXT NOT NULL,
                item_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                PRIMARY KEY (supplier_id, item_name),
                FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
            );

            CREATE TABLE IF NOT EXISTS vehicles (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                vehicle_type TEXT NOT NULL,
                home_supplier_id TEXT NOT NULL,
                capacity_units INTEGER NOT NULL,
                speed_kmh REAL NOT NULL,
                flood_capable INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'AVAILABLE',
                FOREIGN KEY (home_supplier_id) REFERENCES suppliers(id)
            );

            CREATE TABLE IF NOT EXISTS roads (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                from_id TEXT NOT NULL,
                to_id TEXT NOT NULL,
                distance_km REAL NOT NULL,
                status TEXT NOT NULL,
                hazard_reason TEXT,
                waypoints_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS delivery_plans (
                id TEXT PRIMARY KEY,
                incident_id TEXT NOT NULL,
                community_id TEXT NOT NULL,
                community_name TEXT NOT NULL,
                supplier_id TEXT NOT NULL,
                supplier_name TEXT NOT NULL,
                vehicle_id TEXT NOT NULL,
                vehicle_name TEXT NOT NULL,
                road_id TEXT NOT NULL,
                road_name TEXT NOT NULL,
                waypoints_json TEXT NOT NULL,
                allocated_items_json TEXT NOT NULL,
                total_units INTEGER NOT NULL,
                capacity_utilization_pct REAL NOT NULL,
                distance_km REAL NOT NULL,
                eta_minutes REAL NOT NULL,
                priority_score REAL NOT NULL,
                weather_risk TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
                notes TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS agent_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                agent_name TEXT NOT NULL,
                status TEXT NOT NULL,
                summary TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )

    if is_database_empty(db_path):
        seed_database(db_path)


def is_database_empty(db_path: Path = DB_PATH) -> bool:
    """Return True if core reference tables have not been populated yet."""
    with get_connection(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM communities").fetchone()[0]
        return count == 0


def seed_database(db_path: Path = DB_PATH, reset: bool = False) -> None:
    """Populate SQLite with the Hyderabad flood emergency baseline dataset."""
    now = _utc_now()
    with get_connection(db_path) as conn:
        if reset:
            for table in (
                "delivery_plans",
                "agent_logs",
                "incidents",
                "roads",
                "vehicles",
                "inventory",
                "suppliers",
                "communities",
            ):
                conn.execute(f"DELETE FROM {table};")

        for c in COMMUNITIES:
            conn.execute(
                """
                INSERT OR REPLACE INTO communities
                (id, name, zone, lat, lon, population_affected, severity, flood_depth_m, water_isolated, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    c["id"],
                    c["name"],
                    c["zone"],
                    c["lat"],
                    c["lon"],
                    c["population_affected"],
                    c["severity"],
                    c["flood_depth_m"],
                    c["water_isolated"],
                    c["notes"],
                ),
            )

        for s in SUPPLIERS:
            conn.execute(
                """
                INSERT OR REPLACE INTO suppliers (id, name, zone, lat, lon, status)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (s["id"], s["name"], s["zone"], s["lat"], s["lon"], s["status"]),
            )
            for item_name, qty in s["inventory"].items():
                conn.execute(
                    """
                    INSERT OR REPLACE INTO inventory (supplier_id, item_name, quantity)
                    VALUES (?, ?, ?)
                    """,
                    (s["id"], item_name, qty),
                )

        for v in VEHICLES:
            conn.execute(
                """
                INSERT OR REPLACE INTO vehicles
                (id, name, vehicle_type, home_supplier_id, capacity_units, speed_kmh, flood_capable, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    v["id"],
                    v["name"],
                    v["vehicle_type"],
                    v["home_supplier_id"],
                    v["capacity_units"],
                    v["speed_kmh"],
                    v["flood_capable"],
                    v["status"],
                ),
            )

        for r in ROADS:
            conn.execute(
                """
                INSERT OR REPLACE INTO roads
                (id, name, from_id, to_id, distance_km, status, hazard_reason, waypoints_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    r["id"],
                    r["name"],
                    r["from_id"],
                    r["to_id"],
                    r["distance_km"],
                    r["status"],
                    r["hazard_reason"],
                    json.dumps(r["waypoints"]),
                ),
            )

        for inc in DEFAULT_INCIDENTS:
            conn.execute(
                """
                INSERT OR REPLACE INTO incidents
                (id, community_id, incident_type, severity, affected_population, hours_elapsed, status, description, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    inc["id"],
                    inc["community_id"],
                    inc["incident_type"],
                    inc["severity"],
                    inc["affected_population"],
                    inc["hours_elapsed"],
                    inc["status"],
                    inc["description"],
                    now,
                ),
            )


def fetch_communities(db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM communities ORDER BY population_affected DESC").fetchall()
        return [dict(r) for r in rows]


def fetch_incidents(
    db_path: Path = DB_PATH,
    status_filter: Optional[str] = None,
) -> List[Dict[str, Any]]:
    query = """
        SELECT i.*, c.name AS community_name, c.zone, c.lat, c.lon,
               c.flood_depth_m, c.water_isolated
        FROM incidents i
        JOIN communities c ON i.community_id = c.id
    """
    params: List[Any] = []
    if status_filter:
        query += " WHERE i.status = ?"
        params.append(status_filter)
    query += " ORDER BY i.created_at DESC, i.affected_population DESC"
    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def fetch_suppliers_with_inventory(db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        suppliers = [dict(r) for r in conn.execute("SELECT * FROM suppliers").fetchall()]
        inv_rows = conn.execute("SELECT supplier_id, item_name, quantity FROM inventory").fetchall()
        inv_map: Dict[str, Dict[str, int]] = {}
        for row in inv_rows:
            inv_map.setdefault(row["supplier_id"], {})[row["item_name"]] = row["quantity"]
        for s in suppliers:
            s["inventory"] = inv_map.get(s["id"], {})
        return suppliers


def fetch_vehicles(db_path: Path = DB_PATH, status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    query = "SELECT * FROM vehicles"
    params: List[Any] = []
    if status_filter:
        query += " WHERE status = ?"
        params.append(status_filter)
    query += " ORDER BY capacity_units DESC"
    with get_connection(db_path) as conn:
        return [dict(r) for r in conn.execute(query, params).fetchall()]


def fetch_roads(db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM roads ORDER BY id").fetchall()
        result = []
        for r in rows:
            item = dict(r)
            item["waypoints"] = json.loads(item["waypoints_json"])
            result.append(item)
        return result


def update_road_status(
    road_id: str,
    status: str,
    hazard_reason: str,
    db_path: Path = DB_PATH,
) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE roads SET status = ?, hazard_reason = ? WHERE id = ?",
            (status, hazard_reason, road_id),
        )


def add_incident(
    community_id: str,
    incident_type: str,
    severity: str,
    affected_population: int,
    description: str,
    hours_elapsed: float = 1.0,
    db_path: Path = DB_PATH,
) -> str:
    """Insert a new emergency incident and update community severity."""
    now = _utc_now()
    with get_connection(db_path) as conn:
        count = conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
        incident_id = f"INC-2026-{count + 1:03d}"
        conn.execute(
            """
            INSERT INTO incidents
            (id, community_id, incident_type, severity, affected_population, hours_elapsed, status, description, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)
            """,
            (
                incident_id,
                community_id,
                incident_type,
                severity.upper(),
                affected_population,
                hours_elapsed,
                description,
                now,
            ),
        )
        conn.execute(
            "UPDATE communities SET severity = ?, population_affected = ? WHERE id = ?",
            (severity.upper(), affected_population, community_id),
        )
    return incident_id


def restock_supplier_item(
    supplier_id: str,
    item_name: str,
    add_quantity: int,
    db_path: Path = DB_PATH,
) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO inventory (supplier_id, item_name, quantity)
            VALUES (?, ?, ?)
            ON CONFLICT(supplier_id, item_name)
            DO UPDATE SET quantity = quantity + excluded.quantity
            """,
            (supplier_id, item_name, max(0, add_quantity)),
        )


def save_delivery_plans(plans: List[Dict[str, Any]], db_path: Path = DB_PATH) -> None:
    """Replace stale PENDING_APPROVAL plans and persist new coordinator plans."""
    now = _utc_now()
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM delivery_plans WHERE status = 'PENDING_APPROVAL'")
        for p in plans:
            conn.execute(
                """
                INSERT OR REPLACE INTO delivery_plans
                (id, incident_id, community_id, community_name, supplier_id, supplier_name,
                 vehicle_id, vehicle_name, road_id, road_name, waypoints_json, allocated_items_json,
                 total_units, capacity_utilization_pct, distance_km, eta_minutes, priority_score,
                 weather_risk, status, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    p["id"],
                    p["incident_id"],
                    p["community_id"],
                    p["community_name"],
                    p["supplier_id"],
                    p["supplier_name"],
                    p["vehicle_id"],
                    p["vehicle_name"],
                    p["road_id"],
                    p["road_name"],
                    json.dumps(p["waypoints"]),
                    json.dumps(p["allocated_items"]),
                    p["total_units"],
                    p["capacity_utilization_pct"],
                    p["distance_km"],
                    p["eta_minutes"],
                    p["priority_score"],
                    p["weather_risk"],
                    p.get("status", "PENDING_APPROVAL"),
                    p.get("notes", ""),
                    now,
                    now,
                ),
            )


def fetch_delivery_plans(db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM delivery_plans ORDER BY priority_score DESC, updated_at DESC"
        ).fetchall()
        plans = []
        for r in rows:
            d = dict(r)
            d["waypoints"] = json.loads(d["waypoints_json"])
            d["allocated_items"] = json.loads(d["allocated_items_json"])
            plans.append(d)
        return plans


def approve_delivery_plan(plan_id: str, db_path: Path = DB_PATH) -> Dict[str, Any]:
    """Approve a pending delivery plan: deduct inventory, dispatch vehicle, update incident."""
    now = _utc_now()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM delivery_plans WHERE id = ?", (plan_id,)
        ).fetchone()
        if not row:
            return {"ok": False, "message": f"Plan {plan_id} not found."}
        if row["status"] != "PENDING_APPROVAL":
            return {"ok": False, "message": f"Plan {plan_id} is already {row['status']}."}

        vehicle = conn.execute(
            "SELECT status FROM vehicles WHERE id = ?", (row["vehicle_id"],)
        ).fetchone()
        if not vehicle or vehicle["status"] != "AVAILABLE":
            return {
                "ok": False,
                "message": f"Vehicle {row['vehicle_id']} is no longer AVAILABLE.",
            }

        allocated_items = json.loads(row["allocated_items_json"])
        for item_name, qty in allocated_items.items():
            inv = conn.execute(
                "SELECT quantity FROM inventory WHERE supplier_id = ? AND item_name = ?",
                (row["supplier_id"], item_name),
            ).fetchone()
            available = inv["quantity"] if inv else 0
            if available < qty:
                return {
                    "ok": False,
                    "message": (
                        f"Insufficient {item_name} at {row['supplier_name']} "
                        f"(needed {qty}, available {available})."
                    ),
                }

        for item_name, qty in allocated_items.items():
            conn.execute(
                "UPDATE inventory SET quantity = quantity - ? WHERE supplier_id = ? AND item_name = ?",
                (qty, row["supplier_id"], item_name),
            )

        conn.execute(
            "UPDATE vehicles SET status = 'DISPATCHED' WHERE id = ?",
            (row["vehicle_id"],),
        )
        conn.execute(
            "UPDATE incidents SET status = 'DISPATCHED' WHERE id = ?",
            (row["incident_id"],),
        )
        conn.execute(
            "UPDATE delivery_plans SET status = 'DISPATCHED', updated_at = ? WHERE id = ?",
            (now, plan_id),
        )

    return {"ok": True, "message": f"Plan {plan_id} approved and dispatched."}


def mark_plan_delivered(plan_id: str, db_path: Path = DB_PATH) -> Dict[str, Any]:
    """Complete a dispatched delivery, resolve incident, and return vehicle to AVAILABLE."""
    now = _utc_now()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM delivery_plans WHERE id = ?", (plan_id,)
        ).fetchone()
        if not row:
            return {"ok": False, "message": f"Plan {plan_id} not found."}
        if row["status"] != "DISPATCHED":
            return {"ok": False, "message": f"Plan {plan_id} must be DISPATCHED first."}

        conn.execute(
            "UPDATE delivery_plans SET status = 'DELIVERED', updated_at = ? WHERE id = ?",
            (now, plan_id),
        )
        conn.execute(
            "UPDATE vehicles SET status = 'AVAILABLE' WHERE id = ?",
            (row["vehicle_id"],),
        )
        conn.execute(
            "UPDATE incidents SET status = 'RESOLVED' WHERE id = ?",
            (row["incident_id"],),
        )
    return {"ok": True, "message": f"Plan {plan_id} delivered; vehicle {row['vehicle_id']} returned."}


def reject_delivery_plan(plan_id: str, db_path: Path = DB_PATH) -> Dict[str, Any]:
    """Reject a pending plan without mutating stock or fleet."""
    now = _utc_now()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT status FROM delivery_plans WHERE id = ?", (plan_id,)
        ).fetchone()
        if not row:
            return {"ok": False, "message": f"Plan {plan_id} not found."}
        if row["status"] != "PENDING_APPROVAL":
            return {"ok": False, "message": f"Only pending plans can be rejected."}
        conn.execute(
            "UPDATE delivery_plans SET status = 'REJECTED', updated_at = ? WHERE id = ?",
            (now, plan_id),
        )
    return {"ok": True, "message": f"Plan {plan_id} rejected by operator."}


def log_agent_activity(
    run_id: str,
    agent_name: str,
    status: str,
    summary: str,
    payload: Dict[str, Any],
    db_path: Path = DB_PATH,
) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO agent_logs (run_id, agent_name, status, summary, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (run_id, agent_name, status, summary, json.dumps(payload), _utc_now()),
        )


def fetch_agent_logs(limit: int = 30, db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM agent_logs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        logs = []
        for r in rows:
            item = dict(r)
            item["payload"] = json.loads(item["payload_json"])
            logs.append(item)
        return logs
