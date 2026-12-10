"""Folium + OpenStreetMap tactical visualization utilities for Hyderabad."""

from typing import Any, Dict, List
import folium

from config import HYDERABAD_CENTER


def _severity_color(severity: str) -> str:
    sev = severity.upper()
    if sev == "CRITICAL":
        return "red"
    if sev == "HIGH":
        return "orange"
    return "lightred"


def build_hyderabad_map(
    communities: List[Dict[str, Any]],
    suppliers: List[Dict[str, Any]],
    roads: List[Dict[str, Any]],
    delivery_plans: List[Dict[str, Any]],
) -> folium.Map:
    """Create a tactical Folium map showing communities, depots, hazards, and routes."""
    fmap = folium.Map(
        location=list(HYDERABAD_CENTER),
        zoom_start=12,
        tiles="OpenStreetMap",
        control_scale=True,
    )

    hazards_group = folium.FeatureGroup(name="Flooded / Congested Roads", show=True)
    routes_group = folium.FeatureGroup(name="Recommended & Active Routes", show=True)
    depots_group = folium.FeatureGroup(name="Relief Depots (Suppliers)", show=True)
    communities_group = folium.FeatureGroup(name="Affected Communities", show=True)

    plan_by_community = {p["community_id"]: p for p in delivery_plans if p["status"] != "REJECTED"}

    # 1. Road network hazards
    for r in roads:
        status = str(r["status"]).upper()
        if status == "FLOODED_BLOCKED":
            folium.PolyLine(
                locations=r["waypoints"],
                color="#EF4444",
                weight=4.5,
                opacity=0.9,
                dash_array="8, 8",
                tooltip=f"BLOCKED ({r['id']}): {r['name']} — {r['hazard_reason']}",
                popup=folium.Popup(
                    f"<div style='font-family:sans-serif;font-size:12px;'>"
                    f"<b style='color:#DC2626;'>🚫 FLOODED / BLOCKED CORRIDOR</b><br>"
                    f"<b>{r['id']} · {r['name']}</b><br>"
                    f"Distance: {r['distance_km']} km<br>"
                    f"Reason: {r['hazard_reason']}</div>",
                    max_width=300,
                ),
            ).add_to(hazards_group)
        elif status == "CONGESTED":
            folium.PolyLine(
                locations=r["waypoints"],
                color="#F97316",
                weight=3,
                opacity=0.55,
                dash_array="4, 6",
                tooltip=f"CONGESTED ({r['id']}): {r['name']} ({r['distance_km']} km)",
            ).add_to(hazards_group)

    # 2. Recommended / Dispatched / Delivered routes
    for plan in delivery_plans:
        if plan["status"] == "REJECTED":
            continue
        is_dispatched = plan["status"] == "DISPATCHED"
        is_delivered = plan["status"] == "DELIVERED"
        color = "#16A34A" if (is_dispatched or is_delivered) else "#0284C7"
        cargo_rows = "".join(
            f"<tr><td>{k.replace('_', ' ').title()}</td>"
            f"<td style='text-align:right;'><b>{v:,}</b></td></tr>"
            for k, v in plan["allocated_items"].items()
        )
        popup_html = (
            f"<div style='font-family:sans-serif;font-size:12px;min-width:230px;'>"
            f"<b>🚚 {plan['id']} ({plan['status']})</b><br>"
            f"<b>Depot:</b> {plan['supplier_name']}<br>"
            f"<b>Target:</b> {plan['community_name']}<br>"
            f"<b>Corridor:</b> {plan['road_name']} ({plan['distance_km']} km)<br>"
            f"<b>Vehicle:</b> {plan['vehicle_name']}<br>"
            f"<b>ETA:</b> {plan['eta_minutes']} min · <b>Load:</b> {plan['capacity_utilization_pct']}%<br>"
            f"<table style='width:100%;margin-top:6px;border-top:1px solid #cbd5e1;'>"
            f"{cargo_rows}</table></div>"
        )
        folium.PolyLine(
            locations=plan["waypoints"],
            color=color,
            weight=5.5 if not is_delivered else 3,
            opacity=0.95 if not is_delivered else 0.55,
            tooltip=f"{plan['id']} [{plan['status']}]: {plan['supplier_id']} → {plan['community_name']} ({plan['eta_minutes']} min)",
            popup=folium.Popup(popup_html, max_width=340),
        ).add_to(routes_group)

    # 3. Suppliers / Relief depots
    for sup in suppliers:
        inv = sup.get("inventory", {})
        inv_rows = "".join(
            f"<tr><td>{k.replace('_', ' ').title()}</td>"
            f"<td style='text-align:right;'><b>{v:,}</b></td></tr>"
            for k, v in inv.items()
        )
        popup_html = (
            f"<div style='font-family:sans-serif;font-size:12px;min-width:210px;'>"
            f"<b style='color:#1D4ED8;'>📦 {sup['name']}</b><br>"
            f"Zone: {sup['zone']} · Status: <b>{sup['status']}</b>"
            f"<table style='width:100%;margin-top:6px;border-top:1px solid #cbd5e1;'>"
            f"{inv_rows}</table></div>"
        )
        folium.Marker(
            location=[sup["lat"], sup["lon"]],
            tooltip=f"Depot: {sup['name']} ({sum(inv.values()):,} total units)",
            popup=folium.Popup(popup_html, max_width=300),
            icon=folium.Icon(color="blue", icon="home", prefix="fa"),
        ).add_to(depots_group)

    # 4. Affected communities
    for com in communities:
        assigned = plan_by_community.get(com["id"])
        plan_note = (
            f"<br><b>Assigned Plan:</b> {assigned['id']} ({assigned['status']}, ETA {assigned['eta_minutes']}m)"
            if assigned
            else "<br><b>Assigned Plan:</b> None active"
        )
        popup_html = (
            f"<div style='font-family:sans-serif;font-size:12px;min-width:220px;'>"
            f"<b style='color:#DC2626;'>🚨 {com['name']}</b><br>"
            f"Zone: {com['zone']}<br>"
            f"Severity: <b>{com['severity']}</b> · Flood Depth: <b>{com['flood_depth_m']} m</b><br>"
            f"Population Affected: <b>{com['population_affected']:,}</b><br>"
            f"Water Isolated: <b>{'Yes' if com['water_isolated'] else 'No'}</b>"
            f"{plan_note}<br>"
            f"<small style='color:#475569;'>{com.get('notes', '')}</small></div>"
        )
        folium.Marker(
            location=[com["lat"], com["lon"]],
            tooltip=f"{com['name']} ({com['severity']} | {com['population_affected']:,} ppl | {com['flood_depth_m']}m)",
            popup=folium.Popup(popup_html, max_width=310),
            icon=folium.Icon(
                color=_severity_color(com["severity"]),
                icon="exclamation-triangle",
                prefix="fa",
            ),
        ).add_to(communities_group)

    hazards_group.add_to(fmap)
    routes_group.add_to(fmap)
    depots_group.add_to(fmap)
    communities_group.add_to(fmap)
    folium.LayerControl(collapsed=False).add_to(fmap)

    legend_html = """
    <div style="
        position: fixed; bottom: 22px; left: 22px; z-index: 9999;
        background: rgba(10, 17, 32, 0.93); color: #F8FAFC;
        border: 1px solid #334155; border-radius: 8px;
        padding: 10px 14px; font-size: 12px; line-height: 1.65;
        box-shadow: 0 6px 18px rgba(0,0,0,0.45);">
        <div style="font-weight: 700; margin-bottom: 4px; color: #3B82F6;">RESQSWARM TACTICAL LEGEND</div>
        <div><span style="color:#EF4444;">●</span> Critical Community / Flooded Blocked Road</div>
        <div><span style="color:#F97316;">●</span> High Severity / Congested Corridor</div>
        <div><span style="color:#3B82F6;">●</span> Relief Warehouse / Depot</div>
        <div><span style="color:#0284C7;">━</span> Recommended Route (Pending Approval)</div>
        <div><span style="color:#16A34A;">━</span> Approved / Dispatched Route</div>
    </div>
    """
    fmap.get_root().html.add_child(folium.Element(legend_html))
    return fmap
