"""RESQSWARM — Autonomous Emergency Response & Supply Chain Logistics Command Centre."""

import json
from typing import Any, Dict, List, Optional
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit_folium import st_folium

from agents.coordinator_agent import CoordinatorAgent
from config import APP_SUBTITLE, APP_TAGLINE, APP_TITLE, APP_VERSION, DEFAULT_CITY, THEME_COLORS
import database as db
from engine.simulation import trigger_hyderabad_flood_scenario
from utils.map_utils import build_hyderabad_map
from utils.scoring import compute_event_occurrence_probability


def apply_command_theme() -> None:
    """Apply polished dark navy emergency operations centre styling."""
    st.markdown(
        f"""
        <style>
            @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500;700&display=swap');

            html, body, [class*="css"] {{
                font-family: 'Inter', system-ui, -apple-system, sans-serif;
            }}
            .stApp {{
                background: radial-gradient(circle at top right, #101D38 0%, {THEME_COLORS['bg_primary']} 55%);
                color: {THEME_COLORS['text_primary']};
            }}
            section[data-testid="stSidebar"] {{
                background-color: {THEME_COLORS['bg_secondary']};
                border-right: 1px solid {THEME_COLORS['border']};
            }}
            .block-container {{
                padding-top: 1.35rem;
                padding-bottom: 2.2rem;
            }}
            .resq-header {{
                background: linear-gradient(135deg, #111C33 0%, #172A4E 100%);
                border: 1px solid #233554;
                border-left: 5px solid {THEME_COLORS['accent_blue']};
                border-radius: 12px;
                padding: 1.15rem 1.45rem;
                margin-bottom: 1rem;
                box-shadow: 0 8px 24px rgba(0, 0, 0, 0.28);
            }}
            .resq-card {{
                background-color: {THEME_COLORS['bg_card']};
                border: 1px solid {THEME_COLORS['border']};
                border-radius: 11px;
                padding: 1rem 1.2rem;
                margin-bottom: 0.9rem;
                box-shadow: 0 4px 14px rgba(0, 0, 0, 0.2);
            }}
            .kpi-card {{
                background: linear-gradient(180deg, #13203B 0%, #0E172B 100%);
                border: 1px solid #1E293B;
                border-radius: 11px;
                padding: 0.9rem 1.05rem;
                margin-bottom: 0.6rem;
            }}
            .kpi-label {{
                color: {THEME_COLORS['text_muted']};
                font-size: 0.78rem;
                font-weight: 600;
                text-transform: uppercase;
                letter-spacing: 0.05em;
            }}
            .kpi-value {{
                color: {THEME_COLORS['text_primary']};
                font-size: 1.65rem;
                font-weight: 700;
                margin: 0.18rem 0;
                font-family: 'JetBrains Mono', monospace;
            }}
            .kpi-sub {{
                color: {THEME_COLORS['text_muted']};
                font-size: 0.8rem;
            }}
            .pipeline-card {{
                background: #101A30;
                border: 1px solid #1E3A5F;
                border-top: 3px solid {THEME_COLORS['accent_blue']};
                border-radius: 10px;
                padding: 0.85rem;
                min-height: 118px;
            }}
            .badge {{
                display: inline-block;
                border-radius: 999px;
                padding: 0.18rem 0.65rem;
                font-size: 0.76rem;
                font-weight: 700;
                letter-spacing: 0.03em;
            }}
            .badge-live {{
                background: rgba(34, 197, 94, 0.15);
                color: {THEME_COLORS['success_green']};
                border: 1px solid {THEME_COLORS['success_green']};
            }}
            .badge-sim {{
                background: rgba(249, 115, 22, 0.15);
                color: {THEME_COLORS['warning_orange']};
                border: 1px solid {THEME_COLORS['warning_orange']};
            }}
            .badge-crit {{
                background: rgba(239, 68, 68, 0.18);
                color: {THEME_COLORS['emergency_red']};
                border: 1px solid {THEME_COLORS['emergency_red']};
            }}
            .badge-blue {{
                background: rgba(59, 130, 246, 0.18);
                color: {THEME_COLORS['accent_blue']};
                border: 1px solid {THEME_COLORS['accent_blue']};
            }}
            .mono {{
                font-family: 'JetBrains Mono', monospace;
                font-size: 0.85rem;
            }}
            div[data-testid="stMetric"] {{
                background-color: {THEME_COLORS['bg_card']};
                border: 1px solid {THEME_COLORS['border']};
                border-radius: 10px;
                padding: 0.85rem 1rem;
            }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def ensure_initialized() -> None:
    """Ensure SQLite is initialized and an initial coordinator report exists."""
    db.init_db()
    if "force_simulated_weather" not in st.session_state:
        st.session_state.force_simulated_weather = True
    if "sim_rainfall" not in st.session_state:
        st.session_state.sim_rainfall = 42.0
    if "last_report" not in st.session_state or "event_probabilities" not in st.session_state.last_report:
        coordinator = CoordinatorAgent()
        st.session_state.last_report = coordinator.run_swarm(
            force_simulated_weather=st.session_state.force_simulated_weather,
            simulated_rainfall_override=st.session_state.sim_rainfall,
        ).to_dict()


def _format_items_inline(items: Dict[str, int]) -> str:
    return " · ".join(f"{k.replace('_', ' ').title()}: **{v:,}**" for k, v in items.items())


def _render_kpi_card(label: str, value: str, sub: str, accent: str) -> None:
    st.markdown(
        f"""
        <div class="kpi-card" style="border-top: 3px solid {accent};">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            <div class="kpi-sub">{sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_weather_banner(weather: Dict[str, Any]) -> None:
    source = weather.get("data_source", "SIMULATED_FALLBACK")
    is_live = source.startswith("LIVE_API")
    badge_cls = "badge-live" if is_live else "badge-sim"
    risk = weather.get("risk_level", "MODERATE")
    risk_cls = "badge-crit" if risk in ("SEVERE", "HIGH") else "badge-blue"

    st.markdown(
        f"""
        <div class="resq-card" style="border-left: 4px solid {'#22C55E' if is_live else '#F97316'};">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.6rem;">
                <div>
                    <span class="badge {badge_cls}">DATA SOURCE: {source}</span>
                    <span class="badge {risk_cls}" style="margin-left:0.4rem;">FLOOD RISK: {risk}</span>
                    <span class="badge badge-blue" style="margin-left:0.4rem;">
                        HIGH-CLEARANCE FLEET: {'REQUIRED' if weather.get('requires_flood_capable_fleet') else 'OPTIONAL'}
                    </span>
                </div>
                <div class="mono" style="color:{THEME_COLORS['text_muted']};">
                    📍 {weather.get('city', DEFAULT_CITY)} | 🌡️ {weather.get('temperature_c')}°C |
                    🌧️ {weather.get('rainfall_mm_h')} mm/h | 💨 {weather.get('wind_speed_kmh')} km/h
                </div>
            </div>
            <p style="margin:0.55rem 0 0 0; color:{THEME_COLORS['text_primary']}; font-size:0.93rem;">
                <strong>Meteorological Advisory ({weather.get('condition')}):</strong> {weather.get('advisory')}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_community_dossier(
    communities: List[Dict[str, Any]],
    incidents: List[Dict[str, Any]],
    plans: List[Dict[str, Any]],
    roads: List[Dict[str, Any]],
    demands: List[Dict[str, Any]],
) -> None:
    st.subheader("🔎 Community Tactical Dossier & Supply Breakdown")
    if not communities:
        st.info("No communities loaded.")
        return

    com_map = {f"{c['name']} ({c['severity']} · {c['zone']})": c for c in communities}
    selected_label = st.selectbox(
        "Inspect Affected Community Details",
        list(com_map.keys()),
        key="dossier_com_select",
    )
    com = com_map[selected_label]
    com_incidents = [i for i in incidents if i["community_id"] == com["id"]]
    com_plans = [p for p in plans if p["community_id"] == com["id"] and p["status"] != "REJECTED"]
    com_demand = next((d for d in demands if d["community_id"] == com["id"]), None)
    com_roads = [r for r in roads if r["to_id"] == com["id"]]

    d1, d2, d3 = st.columns([1.1, 1.3, 1.2], gap="medium")

    with d1:
        sev = com["severity"]
        sev_cls = "badge-crit" if sev == "CRITICAL" else ("badge-sim" if sev == "HIGH" else "badge-blue")
        st.markdown(
            f"""
            <div class="resq-card">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <strong>{com['name']}</strong>
                    <span class="badge {sev_cls}">{sev}</span>
                </div>
                <p class="mono" style="color:{THEME_COLORS['text_muted']}; margin:0.4rem 0;">
                    ID: {com['id']} · GPS: {com['lat']:.4f}, {com['lon']:.4f}
                </p>
                <p style="margin:0.25rem 0;"><strong>Zone:</strong> {com['zone']}</p>
                <p style="margin:0.25rem 0;"><strong>Population Impacted:</strong> {com['population_affected']:,}</p>
                <p style="margin:0.25rem 0;"><strong>Flood Depth:</strong> {com['flood_depth_m']} m · <strong>Isolated:</strong> {'Yes' if com['water_isolated'] else 'No'}</p>
                <p style="margin:0.45rem 0 0 0; color:{THEME_COLORS['text_muted']}; font-size:0.88rem;">{com.get('notes', '')}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if com_incidents:
            latest_inc = com_incidents[0]
            st.caption(
                f"Active Incident `{latest_inc['id']}` · Status: `{latest_inc['status']}` · "
                f"Hours Elapsed: `{latest_inc['hours_elapsed']}h`"
            )

    with d2:
        st.markdown("**Itemized Relief Requirement vs. Allocated Cargo**")
        latest_plan = com_plans[0] if com_plans else None
        req_items = com_demand["required_items"] if com_demand else {}
        alloc_items = latest_plan["allocated_items"] if latest_plan else {}
        all_keys = sorted(set(req_items.keys()) | set(alloc_items.keys()))
        if all_keys:
            rows = []
            for k in all_keys:
                req_val = int(req_items.get(k, 0))
                alloc_val = int(alloc_items.get(k, 0))
                shortfall = max(req_val - alloc_val, 0)
                rows.append(
                    {
                        "Supply Item": k.replace("_", " ").title(),
                        "Required": req_val,
                        "Allocated": alloc_val,
                        "Shortfall": shortfall,
                    }
                )
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
            total_req = sum(r["Required"] for r in rows)
            total_alloc = sum(r["Allocated"] for r in rows)
            if total_req > 0:
                pct = min(int(round((total_alloc / total_req) * 100)), 100)
                st.progress(pct, text=f"Overall Demand Coverage: {pct}% ({total_alloc:,} / {total_req:,} units)")
        else:
            st.info("Incident resolved or no open demand currently pending.")

    with d3:
        st.markdown("**Assigned Logistics & Corridor Status**")
        if latest_plan:
            st.markdown(
                f"""
                <div class="resq-card">
                    <div><strong>Plan:</strong> <span class="mono">{latest_plan['id']}</span> · <code>{latest_plan['status']}</code></div>
                    <div style="margin-top:0.35rem;"><strong>Depot:</strong> {latest_plan['supplier_name']}</div>
                    <div><strong>Vehicle:</strong> {latest_plan['vehicle_name']} ({latest_plan['capacity_utilization_pct']}% cap)</div>
                    <div><strong>Route:</strong> {latest_plan['road_name']}</div>
                    <div><strong>Distance / ETA:</strong> {latest_plan['distance_km']} km · {latest_plan['eta_minutes']} min</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.warning("No active delivery plan linked to this community.")

        if com_roads:
            road_rows = [
                {
                    "Corridor": r["name"],
                    "From": r["from_id"],
                    "Dist (km)": r["distance_km"],
                    "Status": r["status"],
                }
                for r in com_roads
            ]
            st.dataframe(pd.DataFrame(road_rows), width="stretch", hide_index=True)


def _render_event_probability_section(event_probabilities: List[Dict[str, Any]]) -> None:
    """Render community-level Event Occurrence Probability forecast cards and Plotly chart."""
    if not event_probabilities:
        return

    st.subheader("📈 Event Occurrence & Escalation Probability Forecast (6–24h)")
    st.caption(
        "Simulated operational forecast combining rainfall, wind, standing flood depth, "
        "blocked corridors, and current depot coverage."
    )

    p_col1, p_col2 = st.columns([1.25, 1.0], gap="large")
    with p_col1:
        prob_rows = []
        for ep in event_probabilities:
            prob_rows.append({"Community": ep["community_name"], "Event Type": "Flood Surge", "Probability (%)": ep["flood_surge_probability_pct"]})
            prob_rows.append({"Community": ep["community_name"], "Event Type": "Road Cutoff", "Probability (%)": ep["road_disruption_probability_pct"]})
            prob_rows.append({"Community": ep["community_name"], "Event Type": "24h Supply Shortage", "Probability (%)": ep["supply_shortage_probability_pct"]})
        fig_prob = px.bar(
            pd.DataFrame(prob_rows),
            x="Probability (%)",
            y="Community",
            color="Event Type",
            barmode="group",
            orientation="h",
            range_x=[0, 100],
            template="plotly_dark",
            color_discrete_map={
                "Flood Surge": "#EF4444",
                "Road Cutoff": "#F97316",
                "24h Supply Shortage": "#3B82F6",
            },
            height=265,
        )
        fig_prob.update_layout(
            paper_bgcolor=THEME_COLORS["bg_card"],
            plot_bgcolor=THEME_COLORS["bg_card"],
            margin=dict(l=10, r=10, t=10, b=10),
            legend=dict(orientation="h", yanchor="bottom", y=1.02),
        )
        st.plotly_chart(fig_prob, width="stretch")

    with p_col2:
        for ep in event_probabilities:
            band = ep["risk_band"]
            band_cls = "badge-crit" if band == "IMMINENT" else ("badge-sim" if band == "LIKELY" else "badge-blue")
            drivers_text = " · ".join(ep.get("key_drivers", []))
            st.markdown(
                f"""
                <div class="resq-card" style="padding:0.72rem 0.95rem; margin-bottom:0.55rem;">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <strong>{ep['community_name']}</strong>
                        <span class="badge {band_cls}">{band}: {ep['overall_escalation_probability_pct']}%</span>
                    </div>
                    <div style="font-size:0.82rem; color:{THEME_COLORS['text_muted']}; margin-top:0.28rem;">
                        Flood Surge: <b>{ep['flood_surge_probability_pct']}%</b> ·
                        Road Cutoff: <b>{ep['road_disruption_probability_pct']}%</b> ·
                        Stockout: <b>{ep['supply_shortage_probability_pct']}%</b>
                    </div>
                    <div style="font-size:0.78rem; color:{THEME_COLORS['text_muted']}; margin-top:0.2rem;">
                        Drivers: {drivers_text}
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_overview_page(report: Dict[str, Any]) -> None:
    communities = db.fetch_communities()
    incidents = db.fetch_incidents()
    suppliers = db.fetch_suppliers_with_inventory()
    vehicles = db.fetch_vehicles()
    roads = db.fetch_roads()
    plans = db.fetch_delivery_plans()
    logs = db.fetch_agent_logs(limit=15)

    open_incidents = [i for i in incidents if i["status"] == "OPEN"]
    resolved_incidents = [i for i in incidents if i["status"] == "RESOLVED"]
    active_pop = sum(i["affected_population"] for i in incidents if i["status"] != "RESOLVED")
    pending_plans = [p for p in plans if p["status"] == "PENDING_APPROVAL"]
    dispatched_plans = [p for p in plans if p["status"] == "DISPATCHED"]
    avail_vehicles = [v for v in vehicles if v["status"] == "AVAILABLE"]
    blocked_roads = [r for r in roads if r["status"] == "FLOODED_BLOCKED"]
    total_stock = sum(sum(s["inventory"].values()) for s in suppliers)

    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        _render_kpi_card("Active Incidents", f"{len(open_incidents)}", f"{len(resolved_incidents)} resolved / {len(incidents)} total", THEME_COLORS["emergency_red"])
    with k2:
        _render_kpi_card("People Impacted", f"{active_pop:,}", f"Across {len(communities)} Hyderabad zones", THEME_COLORS["warning_orange"])
    with k3:
        _render_kpi_card("Pending Approvals", f"{len(pending_plans)}", f"{len(dispatched_plans)} convoys in transit", THEME_COLORS["accent_blue"])
    with k4:
        _render_kpi_card("Fleet & Inventory", f"{len(avail_vehicles)}/{len(vehicles)}", f"{total_stock:,} relief units in depots", THEME_COLORS["success_green"])
    with k5:
        _render_kpi_card("Blocked Roads", f"{len(blocked_roads)}", f"{len(roads) - len(blocked_roads)} safe/caution links", THEME_COLORS["emergency_red"])

    render_weather_banner(report["weather"])
    _render_event_probability_section(report.get("event_probabilities", []))

    left, right = st.columns([1.38, 1.0], gap="large")

    with left:
        st.subheader("🗺️ Hyderabad Tactical Operations Map")
        st.caption(
            f"Showing {len(communities)} communities, {len(suppliers)} relief depots, "
            f"{len(blocked_roads)} flooded closures, and {sum(1 for p in plans if p['status'] != 'REJECTED')} active/recommended routes."
        )
        fmap = build_hyderabad_map(communities, suppliers, roads, plans)
        st_folium(fmap, height=500, width=None, returned_objects=[])

    with right:
        st.subheader("✅ Operator Approval Queue")
        if not pending_plans:
            st.success("All generated delivery plans have been processed.")
        else:
            for plan in pending_plans:
                with st.container(border=True):
                    st.markdown(
                        f"**{plan['id']} → {plan['community_name']}** "
                        f"<span class='badge badge-blue'>Priority {plan['priority_score']}</span>",
                        unsafe_allow_html=True,
                    )
                    st.caption(
                        f"Depot: {plan['supplier_name']} | Vehicle: {plan['vehicle_name']} "
                        f"({plan['capacity_utilization_pct']}% cap) | Route: {plan['road_name']} "
                        f"({plan['distance_km']} km, ETA {plan['eta_minutes']} min)"
                    )
                    st.markdown(_format_items_inline(plan["allocated_items"]))
                    c1, c2 = st.columns(2)
                    if c1.button("Approve & Dispatch", key=f"ov_app_{plan['id']}", type="primary", width="stretch"):
                        res = db.approve_delivery_plan(plan["id"])
                        if res["ok"]:
                            st.toast(res["message"], icon="✅")
                        else:
                            st.error(res["message"])
                        st.rerun()
                    if c2.button("Reject", key=f"ov_rej_{plan['id']}", width="stretch"):
                        res = db.reject_delivery_plan(plan["id"])
                        st.toast(res["message"])
                        st.rerun()

        st.subheader("📊 Supply Allocation vs. Demand")
        if report["demands"]:
            plan_lookup = {p["community_id"]: p for p in plans if p["status"] != "REJECTED"}
            chart_rows = []
            for d in report["demands"]:
                alloc = plan_lookup.get(d["community_id"], {}).get("total_units", 0)
                chart_rows.append({"Community": d["community_name"], "Metric": "Required Units", "Units": d["total_units"]})
                chart_rows.append({"Community": d["community_name"], "Metric": "Allocated Units", "Units": alloc})
            fig_cov = px.bar(
                pd.DataFrame(chart_rows),
                x="Units",
                y="Community",
                color="Metric",
                barmode="group",
                orientation="h",
                template="plotly_dark",
                color_discrete_map={"Required Units": "#F97316", "Allocated Units": "#22C55E"},
                height=230,
            )
            fig_cov.update_layout(
                paper_bgcolor=THEME_COLORS["bg_card"],
                plot_bgcolor=THEME_COLORS["bg_card"],
                margin=dict(l=10, r=10, t=10, b=10),
                legend=dict(orientation="h", yanchor="bottom", y=1.02),
            )
            st.plotly_chart(fig_cov, width="stretch")

    st.markdown("---")
    _render_community_dossier(communities, incidents, plans, roads, report.get("demands", []))

    st.markdown("---")
    tab_inc, tab_log = st.tabs(["🚨 Active & Resolved Incidents Table", "🤖 Multi-Agent Activity Stream"])
    with tab_inc:
        if incidents:
            inc_df = pd.DataFrame(incidents)[
                ["id", "community_name", "zone", "incident_type", "severity", "affected_population", "hours_elapsed", "status", "description"]
            ]
            inc_df.columns = ["Incident ID", "Community", "Zone", "Type", "Severity", "Population", "Hours Elapsed", "Status", "Details"]
            st.dataframe(inc_df, width="stretch", hide_index=True)
    with tab_log:
        if logs:
            log_df = pd.DataFrame(logs)[["created_at", "run_id", "agent_name", "status", "summary"]]
            log_df.columns = ["Timestamp", "Run ID", "Agent", "Status", "Action Summary"]
            st.dataframe(log_df, width="stretch", hide_index=True)


def render_simulation_page() -> None:
    st.subheader("🌊 Hyderabad Flood Simulation & Incident Intake")
    col1, col2 = st.columns(2, gap="large")

    with col1:
        st.markdown("#### Flood Disaster Scenario Generator")
        with st.form("flood_sim_form"):
            rainfall = st.slider(
                "Simulated Monsoon Rainfall (mm/hour)",
                min_value=5.0,
                max_value=80.0,
                value=float(st.session_state.sim_rainfall),
                step=2.5,
            )
            block_musi = st.checkbox("Flood & Block Chaderghat Musi Bridge (RD-01)", value=True)
            block_begumpet = st.checkbox("Flood & Block Begumpet Nala Underpass (RD-04)", value=True)
            use_sim_weather = st.checkbox(
                "Use Simulated Flood Weather (uncheck to query live Open-Meteo)",
                value=st.session_state.force_simulated_weather,
            )
            reset_db = st.checkbox(
                "Reset SQLite database to baseline Hyderabad scenario before running",
                value=True,
            )
            submitted = st.form_submit_button(
                "🌊 Run Flood Simulation & Trigger All 6 Agents",
                type="primary",
                width="stretch",
            )

        if submitted:
            st.session_state.force_simulated_weather = use_sim_weather
            st.session_state.sim_rainfall = rainfall
            report = trigger_hyderabad_flood_scenario(
                rainfall_mm_h=rainfall,
                block_musi_bridge=block_musi,
                block_begumpet_underpass=block_begumpet,
                reset_baseline=reset_db,
                force_simulated_weather=use_sim_weather,
            )
            st.session_state.last_report = report.to_dict()
            st.success(f"Simulation complete ({report.run_id}): {len(report.delivery_plans)} delivery plan(s) generated.")
            st.rerun()

    with col2:
        st.markdown("#### Inject New Community Emergency Incident")
        communities = db.fetch_communities()
        com_options = {f"{c['name']} ({c['zone']})": c["id"] for c in communities}
        with st.form("new_incident_form"):
            selected_label = st.selectbox("Affected Community", list(com_options.keys()))
            inc_type = st.selectbox(
                "Emergency Type",
                ["Urban River Flood", "Flash Flood & Drainage Surge", "Medical Evacuation & Relief", "Shelter Supply Shortage"],
            )
            severity = st.selectbox("Severity", ["CRITICAL", "HIGH", "MODERATE", "LOW"])
            pop = st.number_input("Affected Population", min_value=100, max_value=25000, value=2200, step=100)
            desc = st.text_area(
                "Situation Description",
                value="Sudden water level rise reported; community shelter requires immediate drinking water and food kits.",
            )
            add_btn = st.form_submit_button("➕ Log Incident & Re-Run Swarm", width="stretch")

        if add_btn:
            new_id = db.add_incident(
                community_id=com_options[selected_label],
                incident_type=inc_type,
                severity=severity,
                affected_population=int(pop),
                description=desc,
            )
            coordinator = CoordinatorAgent()
            st.session_state.last_report = coordinator.run_swarm(
                force_simulated_weather=st.session_state.force_simulated_weather,
                simulated_rainfall_override=st.session_state.sim_rainfall,
            ).to_dict()
            st.success(f"Logged {new_id} and updated swarm recommendations.")
            st.rerun()

    st.markdown("---")
    st.markdown("#### 🔮 Interactive Event Occurrence Probability Forecaster (What-If Simulator)")
    st.caption(
        "Simulate changing weather and corridor conditions to estimate near-term secondary flood, "
        "road disruption, and supply shortage probabilities (heuristic forecast model)."
    )
    wf1, wf2 = st.columns([1.15, 1.0], gap="large")
    with wf1:
        sim_rain = st.slider("Forecast Rainfall (mm/h)", 0.0, 90.0, float(st.session_state.sim_rainfall), 2.5, key="wf_rain")
        sim_wind = st.slider("Forecast Wind Speed (km/h)", 5.0, 80.0, 34.0, 2.5, key="wf_wind")
        sim_depth = st.slider("Standing Flood Depth (m)", 0.0, 2.5, 1.1, 0.05, key="wf_depth")
        sim_blocked = st.slider("Blocked Access Corridors", 0, 4, 1, 1, key="wf_blocked")
        sim_cov = st.slider("Expected Stock Coverage (%)", 10.0, 100.0, 82.0, 2.0, key="wf_cov")
        sim_sev = st.selectbox("Zone Severity", ["CRITICAL", "HIGH", "MODERATE", "LOW"], key="wf_sev")

    with wf2:
        forecast = compute_event_occurrence_probability(
            rainfall_mm_h=sim_rain,
            wind_speed_kmh=sim_wind,
            flood_depth_m=sim_depth,
            water_isolated=(sim_depth >= 0.8),
            blocked_corridors=sim_blocked,
            total_corridors=3,
            supply_coverage_pct=sim_cov,
            severity=sim_sev,
        )
        fig_gauge = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=forecast["overall_escalation_probability_pct"],
                number={"suffix": "%"},
                title={"text": f"Overall Event Escalation ({forecast['risk_band']})"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar": {"color": "#3B82F6"},
                    "steps": [
                        {"range": [0, 30], "color": "#14532D"},
                        {"range": [30, 55], "color": "#1E3A8A"},
                        {"range": [55, 75], "color": "#9A3412"},
                        {"range": [75, 100], "color": "#7F1D1D"},
                    ],
                },
            )
        )
        fig_gauge.update_layout(
            template="plotly_dark",
            paper_bgcolor=THEME_COLORS["bg_card"],
            height=245,
            margin=dict(l=20, r=20, t=45, b=10),
        )
        st.plotly_chart(fig_gauge, width="stretch")
        g1, g2, g3 = st.columns(3)
        g1.metric("Flood Surge", f"{forecast['flood_surge_probability_pct']}%")
        g2.metric("Road Cutoff", f"{forecast['road_disruption_probability_pct']}%")
        g3.metric("Stockout", f"{forecast['supply_shortage_probability_pct']}%")
        st.caption(f"**Key Drivers:** {' · '.join(forecast['key_drivers'])}")

    st.markdown("---")
    st.markdown("#### 🛣️ Road Corridor Hazard Controls & GPS Waypoint Inspector")
    roads = db.fetch_roads()
    for r in roads:
        c1, c2, c3, c4 = st.columns([2.5, 1.0, 1.2, 0.9])
        c1.write(f"**{r['id']} · {r['name']}** ({r['distance_km']} km)")
        c1.caption(f"{r['from_id']} → {r['to_id']} · {r['hazard_reason']}")
        c2.write(f"`{r['status']}`")
        new_status = c3.selectbox(
            "Status",
            ["OPEN", "CONGESTED", "FLOODED_BLOCKED"],
            index=["OPEN", "CONGESTED", "FLOODED_BLOCKED"].index(r["status"]),
            key=f"rd_sel_{r['id']}",
            label_visibility="collapsed",
        )
        if c4.button("Update", key=f"rd_btn_{r['id']}", width="stretch"):
            reason = (
                "Operator marked road flooded/impassable"
                if new_status == "FLOODED_BLOCKED"
                else ("Operator marked corridor congested" if new_status == "CONGESTED" else "Operator cleared corridor")
            )
            db.update_road_status(r["id"], new_status, reason)
            coordinator = CoordinatorAgent()
            st.session_state.last_report = coordinator.run_swarm(
                force_simulated_weather=st.session_state.force_simulated_weather,
                simulated_rainfall_override=st.session_state.sim_rainfall,
            ).to_dict()
            st.rerun()

    with st.expander("📍 Inspect Corridor GPS Waypoints"):
        road_sel = st.selectbox("Select Corridor", [f"{r['id']} — {r['name']}" for r in roads])
        chosen_road = next(r for r in roads if f"{r['id']} — {r['name']}" == road_sel)
        wp_df = pd.DataFrame(chosen_road["waypoints"], columns=["Latitude", "Longitude"])
        wp_df.index = [f"Waypoint {i+1}" for i in range(len(wp_df))]
        st.dataframe(wp_df, width="stretch")


def render_agents_page(report: Dict[str, Any]) -> None:
    st.subheader("🤖 Six-Agent Decision Engine & Coordinator")

    top_c1, top_c2, top_c3 = st.columns([2.2, 1.0, 1.0])
    with top_c1:
        st.markdown(
            f"Run ID: <span class='mono'>{report['run_id']}</span> · "
            f"Constraint Validation: <span class='badge {'badge-live' if report['validation_passed'] else 'badge-crit'}'>"
            f"{'PASS' if report['validation_passed'] else 'ERROR'}</span>",
            unsafe_allow_html=True,
        )
    with top_c2:
        st.download_button(
            "⬇️ Export Swarm JSON",
            data=json.dumps(report, indent=2),
            file_name=f"resqswarm_{report['run_id']}.json",
            mime="application/json",
            width="stretch",
        )
    with top_c3:
        if st.button("🔄 Re-Run All 6 Agents", type="primary", width="stretch"):
            coordinator = CoordinatorAgent()
            st.session_state.last_report = coordinator.run_swarm(
                force_simulated_weather=st.session_state.force_simulated_weather,
                simulated_rainfall_override=st.session_state.sim_rainfall,
            ).to_dict()
            st.rerun()

    # Visual 6-agent pipeline strip
    p_cols = st.columns(6)
    pipeline_items = [
        ("1. Weather Agent", f"Risk: {report['weather']['risk_level']}", f"{report['weather']['rainfall_mm_h']} mm/h"),
        ("2. Demand Agent", f"{len(report['demands'])} Incidents", f"{sum(d['total_units'] for d in report['demands']):,} units req"),
        ("3. Route Agent", f"{len(report['safe_routes'])} Safe", f"{len(report['rejected_routes'])} blocked rejected"),
        ("4. Supply Agent", "3 Depots Checked", f"{len(report['delivery_plans'])} matches"),
        ("5. Fleet Agent", f"{len(report['delivery_plans'])} Assigned", "Capacity + flood checked"),
        ("6. Coordinator", f"{len(report['delivery_plans'])} Plans", "Validation PASS" if report["validation_passed"] else "Validation ERR"),
    ]
    for col, (title, stat, detail) in zip(p_cols, pipeline_items):
        with col:
            st.markdown(
                f"""
                <div class="pipeline-card">
                    <div style="font-weight:700; font-size:0.85rem; color:{THEME_COLORS['accent_blue']};">{title}</div>
                    <div style="font-size:1.05rem; font-weight:700; margin:0.35rem 0;">{stat}</div>
                    <div style="font-size:0.78rem; color:{THEME_COLORS['text_muted']};">{detail}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("")
    render_weather_banner(report["weather"])
    st.info(
        f"**Coordinator Decision ({report.get('timestamp_utc', 'N/A')}):** "
        f"{report.get('decision_explanation', 'All six agents executed and validated.')}"
    )

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("#### 1️⃣ Weather Agent Telemetry")
        st.json(report["weather"])

        st.markdown("#### 2️⃣ Demand Agent Output")
        if report["demands"]:
            dem_rows = [
                {
                    "Incident": d["incident_id"],
                    "Community": d["community_name"],
                    "Severity": d["severity"],
                    "Priority": d["priority_score"],
                    "Water (L)": d["required_items"]["water_liters"],
                    "Food Kits": d["required_items"]["food_kits"],
                    "Medical": d["required_items"]["medical_packs"],
                    "Blankets": d["required_items"]["blankets"],
                }
                for d in report["demands"]
            ]
            st.dataframe(pd.DataFrame(dem_rows), width="stretch", hide_index=True)
        else:
            st.info("No OPEN incidents for Demand Agent to evaluate.")

    with c2:
        st.markdown("#### 3️⃣ Route Agent — Hazard Filtering")
        st.markdown("**🚫 Rejected Flooded / Blocked Roads**")
        if report["rejected_routes"]:
            rej_df = pd.DataFrame(report["rejected_routes"])[
                ["road_id", "road_name", "status", "hazard_reason"]
            ]
            rej_df.columns = ["ID", "Corridor", "Status", "Rejection Reason"]
            st.dataframe(rej_df, width="stretch", hide_index=True)
        else:
            st.success("All corridors currently passable.")

        st.markdown("**🟢 Safe Usable Corridors (Ranked by Effective Cost)**")
        if report["safe_routes"]:
            safe_df = pd.DataFrame(report["safe_routes"])[
                ["road_id", "road_name", "distance_km", "status", "effective_cost"]
            ]
            safe_df.columns = ["ID", "Corridor", "Distance (km)", "Status", "Cost Score"]
            st.dataframe(safe_df, width="stretch", hide_index=True)

    st.markdown("#### 4️⃣–6️⃣ Supply, Fleet & Coordinator Consolidated Plans")
    if report["delivery_plans"]:
        plan_rows = [
            {
                "Plan": p["id"],
                "Community": p["community_name"],
                "Priority": p["priority_score"],
                "Supplier": p["supplier_name"],
                "Vehicle": p["vehicle_name"],
                "Utilization %": p["capacity_utilization_pct"],
                "Safe Route": p["road_name"],
                "ETA (min)": p["eta_minutes"],
                "Total Units": p["total_units"],
                "Notes": p["notes"],
            }
            for p in report["delivery_plans"]
        ]
        st.dataframe(pd.DataFrame(plan_rows), width="stretch", hide_index=True)
    else:
        st.info("No new pending delivery plans generated in this run.")

    if report["unassigned_incidents"]:
        st.warning("Unassigned Incidents (Resource / Route Constraints):")
        st.dataframe(pd.DataFrame(report["unassigned_incidents"]), width="stretch", hide_index=True)

    with st.expander("📜 Full SQLite Agent Audit Trail (Latest 30 Entries)"):
        logs = db.fetch_agent_logs(limit=30)
        if logs:
            st.dataframe(
                pd.DataFrame(logs)[["id", "created_at", "run_id", "agent_name", "status", "summary"]],
                width="stretch",
                hide_index=True,
            )


def render_logistics_page() -> None:
    st.subheader("📦 Supplier Inventory & Emergency Fleet Readiness")
    suppliers = db.fetch_suppliers_with_inventory()
    vehicles = db.fetch_vehicles()

    totals = {"water_liters": 0, "food_kits": 0, "medical_packs": 0, "blankets": 0}
    inv_records: List[Dict[str, Any]] = []
    for s in suppliers:
        for item, qty in s["inventory"].items():
            totals[item] = totals.get(item, 0) + qty
            inv_records.append(
                {
                    "Supplier": s["name"],
                    "Item": item.replace("_", " ").title(),
                    "Quantity": qty,
                }
            )

    sc1, sc2, sc3, sc4 = st.columns(4)
    with sc1:
        _render_kpi_card("Drinking Water", f"{totals['water_liters']:,} L", "Across all relief depots", THEME_COLORS["accent_blue"])
    with sc2:
        _render_kpi_card("Food Kits", f"{totals['food_kits']:,}", "48-hour ready rations", THEME_COLORS["accent_cyan"])
    with sc3:
        _render_kpi_card("Medical Packs", f"{totals['medical_packs']:,}", "Trauma & waterborne meds", THEME_COLORS["warning_orange"])
    with sc4:
        _render_kpi_card("Emergency Blankets", f"{totals['blankets']:,}", "Shelter thermal kits", THEME_COLORS["success_green"])

    inv_df = pd.DataFrame(inv_records)
    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("#### Warehouse Stock Levels")
        fig_inv = px.bar(
            inv_df,
            x="Supplier",
            y="Quantity",
            color="Item",
            barmode="group",
            template="plotly_dark",
            color_discrete_sequence=["#3B82F6", "#06B6D4", "#F97316", "#22C55E"],
        )
        fig_inv.update_layout(
            paper_bgcolor=THEME_COLORS["bg_card"],
            plot_bgcolor=THEME_COLORS["bg_card"],
            margin=dict(l=15, r=15, t=25, b=15),
        )
        st.plotly_chart(fig_inv, width="stretch")

    with c2:
        st.markdown("#### Fleet Capacity & Availability")
        veh_df = pd.DataFrame(vehicles)
        fig_veh = go.Figure(
            go.Bar(
                x=veh_df["capacity_units"],
                y=veh_df["name"],
                orientation="h",
                marker_color=["#22C55E" if s == "AVAILABLE" else "#F97316" for s in veh_df["status"]],
                text=[f"{cap:,} units ({st_val})" for cap, st_val in zip(veh_df["capacity_units"], veh_df["status"])],
                textposition="auto",
            )
        )
        fig_veh.update_layout(
            template="plotly_dark",
            paper_bgcolor=THEME_COLORS["bg_card"],
            plot_bgcolor=THEME_COLORS["bg_card"],
            yaxis=dict(autorange="reversed"),
            margin=dict(l=15, r=15, t=25, b=15),
            xaxis_title="Capacity (Units)",
        )
        st.plotly_chart(fig_veh, width="stretch")

    st.markdown("#### Depot Stock Matrix & Fleet Roster")
    depot_rows = []
    for s in suppliers:
        row = {"Depot ID": s["id"], "Warehouse": s["name"], "Zone": s["zone"], "Status": s["status"]}
        for k, v in s["inventory"].items():
            row[k.replace("_", " ").title()] = v
        depot_rows.append(row)
    st.dataframe(pd.DataFrame(depot_rows), width="stretch", hide_index=True)

    v_display = pd.DataFrame(vehicles)[
        ["id", "name", "vehicle_type", "home_supplier_id", "capacity_units", "speed_kmh", "flood_capable", "status"]
    ]
    v_display["flood_capable"] = v_display["flood_capable"].map({1: "Yes", 0: "No"})
    v_display.columns = ["ID", "Vehicle", "Type", "Home Depot", "Capacity", "Speed (km/h)", "Flood Capable", "Status"]
    st.dataframe(v_display, width="stretch", hide_index=True)

    st.markdown("#### ➕ Restock Warehouse Inventory")
    with st.form("restock_form"):
        rc1, rc2, rc3, rc4 = st.columns([2, 1.5, 1.2, 1])
        sup_map = {s["name"]: s["id"] for s in suppliers}
        sup_choice = rc1.selectbox("Depot", list(sup_map.keys()))
        item_choice = rc2.selectbox("Item", ["water_liters", "food_kits", "medical_packs", "blankets"])
        add_qty = rc3.number_input("Add Quantity", min_value=100, max_value=50000, value=5000, step=500)
        restock_btn = rc4.form_submit_button("Restock", width="stretch")

    if restock_btn:
        db.restock_supplier_item(sup_map[sup_choice], item_choice, int(add_qty))
        st.success(f"Added {int(add_qty):,} {item_choice} to {sup_choice}.")
        st.rerun()


def render_dispatch_page() -> None:
    st.subheader("🚚 Human-in-the-Loop Delivery Dispatch & Manifest")
    plans = db.fetch_delivery_plans()

    pending = [p for p in plans if p["status"] == "PENDING_APPROVAL"]
    dispatched = [p for p in plans if p["status"] == "DISPATCHED"]
    history = [p for p in plans if p["status"] in ("DELIVERED", "REJECTED")]

    top1, top2, top3 = st.columns([2.2, 1.1, 1.1])
    with top1:
        st.caption(
            f"Pending: {len(pending)} · In Transit: {len(dispatched)} · Completed/Rejected: {len(history)}"
        )
    with top2:
        if plans:
            manifest_df = pd.DataFrame(
                [
                    {
                        "Plan": p["id"],
                        "Incident": p["incident_id"],
                        "Community": p["community_name"],
                        "Supplier": p["supplier_name"],
                        "Vehicle": p["vehicle_name"],
                        "Route": p["road_name"],
                        "Distance_km": p["distance_km"],
                        "ETA_min": p["eta_minutes"],
                        "Total_Units": p["total_units"],
                        "Status": p["status"],
                    }
                    for p in plans
                ]
            )
            st.download_button(
                "⬇️ Export Manifest CSV",
                data=manifest_df.to_csv(index=False),
                file_name="resqswarm_dispatch_manifest.csv",
                mime="text/csv",
                width="stretch",
            )
    with top3:
        if pending and st.button("✅ Approve All Pending", type="primary", width="stretch"):
            approved_count = 0
            for p in pending:
                res = db.approve_delivery_plan(p["id"])
                if res["ok"]:
                    approved_count += 1
            st.toast(f"Approved & dispatched {approved_count} delivery plan(s).", icon="🚚")
            st.rerun()

    st.markdown(f"#### ⏳ Pending Operator Approval ({len(pending)})")
    if not pending:
        st.info("No delivery plans currently pending approval.")
    for p in pending:
        with st.container(border=True):
            c1, c2, c3 = st.columns([2.1, 1.5, 1.0])
            with c1:
                st.markdown(f"### {p['id']} — {p['community_name']}")
                st.write(
                    f"**Origin Depot:** {p['supplier_name']} → **Corridor:** {p['road_name']} "
                    f"(`{p['distance_km']} km`, ETA `{p['eta_minutes']} min`)"
                )
                cargo_df = pd.DataFrame(
                    [
                        {"Item": k.replace("_", " ").title(), "Allocated Qty": v}
                        for k, v in p["allocated_items"].items()
                    ]
                )
                st.dataframe(cargo_df, width="stretch", hide_index=True)
                if p["notes"]:
                    st.caption(p["notes"])
            with c2:
                st.metric("Priority Score", p["priority_score"], f"Weather Risk: {p['weather_risk']}")
                st.write(f"**Vehicle:** {p['vehicle_name']}")
                st.write(f"**Total Cargo:** {p['total_units']:,} units")
                st.progress(min(int(p["capacity_utilization_pct"]), 100), text=f"Capacity Utilization: {p['capacity_utilization_pct']}%")
            with c3:
                if st.button("✅ Approve & Dispatch", key=f"disp_app_{p['id']}", type="primary", width="stretch"):
                    res = db.approve_delivery_plan(p["id"])
                    if res["ok"]:
                        st.toast(res["message"], icon="✅")
                    else:
                        st.error(res["message"])
                    st.rerun()
                if st.button("❌ Reject Plan", key=f"disp_rej_{p['id']}", width="stretch"):
                    res = db.reject_delivery_plan(p["id"])
                    st.toast(res["message"])
                    st.rerun()

    st.markdown(f"#### 🚚 Active Dispatched Convoys ({len(dispatched)})")
    if not dispatched:
        st.info("No convoys currently in transit.")
    for p in dispatched:
        with st.container(border=True):
            c1, c2 = st.columns([3.5, 1.2])
            with c1:
                st.markdown(f"**{p['id']} · {p['vehicle_name']}** en route to **{p['community_name']}**")
                st.caption(
                    f"From {p['supplier_name']} via {p['road_name']} ({p['distance_km']} km, ETA {p['eta_minutes']} min) · "
                    f"Dispatched at {p['updated_at']}"
                )
                st.markdown(_format_items_inline(p["allocated_items"]))
            with c2:
                if st.button("📦 Mark Delivered", key=f"deliv_{p['id']}", type="primary", width="stretch"):
                    res = db.mark_plan_delivered(p["id"])
                    if res["ok"]:
                        st.toast(res["message"], icon="📦")
                    else:
                        st.error(res["message"])
                    st.rerun()

    st.markdown(f"#### 📜 Completed & Rejected History ({len(history)})")
    if history:
        hist_df = pd.DataFrame(history)[
            ["id", "community_name", "supplier_name", "vehicle_name", "road_name", "total_units", "status", "updated_at"]
        ]
        hist_df.columns = ["Plan", "Community", "Supplier", "Vehicle", "Route", "Units", "Status", "Updated"]
        st.dataframe(hist_df, width="stretch", hide_index=True)


def main() -> None:
    st.set_page_config(
        page_title=f"{APP_TITLE} | Command Centre",
        page_icon="🚨",
        layout="wide",
    )
    apply_command_theme()
    ensure_initialized()
    report = st.session_state.last_report

    with st.sidebar:
        st.markdown(f"## 🚨 {APP_TITLE}")
        st.caption(f"v{APP_VERSION} · {DEFAULT_CITY}")

        page = st.radio(
            "Operations Navigation",
            [
                "Command Overview",
                "Disaster Simulation & Intake",
                "Multi-Agent Intelligence",
                "Logistics, Inventory & Fleet",
                "Delivery Dispatch & Approvals",
            ],
        )

        st.markdown("---")
        plans_now = db.fetch_delivery_plans()
        inc_now = db.fetch_incidents()
        st.markdown(
            f"""
            <div class="resq-card" style="padding:0.75rem 0.9rem;">
                <div style="font-size:0.75rem; color:{THEME_COLORS['text_muted']}; font-weight:700;">LIVE SWARM TELEMETRY</div>
                <div class="mono" style="margin-top:0.35rem;">Run: {report['run_id']}</div>
                <div class="mono">Open Incidents: {sum(1 for i in inc_now if i['status'] == 'OPEN')}</div>
                <div class="mono">Pending Plans: {sum(1 for p in plans_now if p['status'] == 'PENDING_APPROVAL')}</div>
                <div class="mono">In Transit: {sum(1 for p in plans_now if p['status'] == 'DISPATCHED')}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        weather_mode = st.radio(
            "Weather Feed Mode",
            ["Simulated Flood Scenario", "Live Open-Meteo API (auto-fallback)"],
            index=0 if st.session_state.force_simulated_weather else 1,
        )
        st.session_state.force_simulated_weather = weather_mode.startswith("Simulated")

        if st.button("⚡ Run 6-Agent Swarm", type="primary", width="stretch"):
            coordinator = CoordinatorAgent()
            st.session_state.last_report = coordinator.run_swarm(
                force_simulated_weather=st.session_state.force_simulated_weather,
                simulated_rainfall_override=st.session_state.sim_rainfall,
            ).to_dict()
            st.toast("Swarm analysis complete.", icon="🤖")
            st.rerun()

        if st.button("🌊 Trigger Hyderabad Flood Demo", width="stretch"):
            st.session_state.force_simulated_weather = True
            st.session_state.sim_rainfall = 45.0
            st.session_state.last_report = trigger_hyderabad_flood_scenario(
                rainfall_mm_h=45.0,
                block_musi_bridge=True,
                block_begumpet_underpass=True,
                reset_baseline=True,
                force_simulated_weather=True,
            ).to_dict()
            st.toast("Hyderabad flood demo reset & executed.", icon="🌊")
            st.rerun()

        if st.button("🔄 Reset Baseline Database", width="stretch"):
            db.seed_database(reset=True)
            coordinator = CoordinatorAgent()
            st.session_state.last_report = coordinator.run_swarm(
                force_simulated_weather=st.session_state.force_simulated_weather,
                simulated_rainfall_override=st.session_state.sim_rainfall,
            ).to_dict()
            st.toast("Database restored to baseline.", icon="🔄")
            st.rerun()

    st.markdown(
        f"""
        <div class="resq-header">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
                <div>
                    <h1 style="margin:0; font-size:1.75rem;">🚨 {APP_TITLE} — Emergency Command Centre</h1>
                    <p style="margin:0.2rem 0 0 0; color:{THEME_COLORS['text_muted']};">
                        <strong>{APP_TAGLINE}</strong> · {APP_SUBTITLE} · Active Theatre: <strong>{DEFAULT_CITY}</strong>
                    </p>
                </div>
                <div>
                    <span class="badge badge-blue">6 AGENTS ONLINE</span>
                    <span class="badge badge-live" style="margin-left:0.35rem;">SQLITE PERSISTENCE</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if page == "Command Overview":
        render_overview_page(report)
    elif page == "Disaster Simulation & Intake":
        render_simulation_page()
    elif page == "Multi-Agent Intelligence":
        render_agents_page(report)
    elif page == "Logistics, Inventory & Fleet":
        render_logistics_page()
    elif page == "Delivery Dispatch & Approvals":
        render_dispatch_page()


if __name__ == "__main__":
    main()
