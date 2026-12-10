# RESQSWARM

**Autonomous Emergency Response & Supply Chain Logistics Swarm** built with Python, Streamlit, SQLite, Folium, and Plotly.

## Implemented Capabilities

- **6 Specialized AI Agents (`agents/`):**
  - `WeatherAgent`: Queries live Open-Meteo weather for Hyderabad with automatic fallback to simulated monsoon flood data (source clearly labeled).
  - `DemandAgent`: Calculates 48-hour survival requirements (`water_liters`, `food_kits`, `medical_packs`, `blankets`) and emergency priority scores.
  - `SupplyAgent`: Matches community demands against real-time SQLite depot inventory.
  - `RouteAgent`: Evaluates road corridors and rejects `FLOODED_BLOCKED` roads (e.g., Musi Bridge, Begumpet Underpass) in favor of safe elevated bypasses.
  - `FleetAgent`: Assigns available vehicles respecting capacity limits and flood-clearance requirements.
  - `CoordinatorAgent`: Orchestrates all agents, validates constraints, saves delivery plans, and records audit logs.
- **Optimization & Flood Simulation (`engine/`):** Constrained multi-incident allocation (`optimizer.py`) and configurable Hyderabad flood disaster generator (`simulation.py`).
- **Persistence & Human-in-the-Loop Dispatch (`database.py`):** SQLite persistence for incidents, stock, fleet, roads, delivery approvals, dispatch tracking, and delivery completion.
- **Tactical Map & Analytics (`utils/map_utils.py`, `app.py`):** Dark-themed Folium map + Plotly inventory/fleet charts inside a multi-view Streamlit command centre.

## Run Instructions (Windows PowerShell)

```powershell
cd C:\Users\uzmaa\.gemini\antigravity\scratch\RESQSWARM
.\.venv\Scripts\streamlit.exe run app.py
```
