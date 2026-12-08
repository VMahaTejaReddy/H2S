"""Shared NetworkX flood-aware transport graph builder and path helpers."""

from __future__ import annotations

from typing import Any

import networkx as nx

from app.db.database import DatabaseManager


async def build_flood_graph(
    db: DatabaseManager,
    scenario_id: str,
    *,
    max_wading_m: float = 0.65,
    ignore_closures: bool = False,
) -> nx.DiGraph:
    """Build a capability-filtered NetworkX DiGraph from SQLite map_nodes and map_edges."""
    graph = nx.DiGraph()
    async with db.connect() as conn:
        node_cur = await conn.execute(
            "SELECT * FROM map_nodes WHERE scenario_id = ?", (scenario_id,)
        )
        for row in await node_cur.fetchall():
            graph.add_node(row["id"], **dict(row))

        edge_cur = await conn.execute(
            "SELECT * FROM map_edges WHERE scenario_id = ?", (scenario_id,)
        )
        for edge in await edge_cur.fetchall():
            if not ignore_closures:
                if edge["status"] == "CLOSED":
                    continue
                if edge["current_depth_m"] > max_wading_m:
                    continue

            # Weight travel time with flood depth risk penalty for safer routing
            depth_ratio = (
                edge["current_depth_m"] / max(edge["max_safe_depth_m"], 0.1)
            )
            penalty_multiplier = 1.0 + (0.6 * max(0.0, depth_ratio))
            weight_min = round(edge["base_travel_min"] * penalty_multiplier, 2)
            graph.add_edge(
                edge["from_node_id"],
                edge["to_node_id"],
                id=edge["id"],
                road_name=edge["road_name"],
                distance_km=edge["distance_km"],
                base_travel_min=edge["base_travel_min"],
                current_depth_m=edge["current_depth_m"],
                max_safe_depth_m=edge["max_safe_depth_m"],
                status=edge["status"],
                weight=weight_min,
            )
    return graph


def compute_route_metrics(graph: nx.DiGraph, path: list[str]) -> dict[str, Any]:
    """Compute total ETA (minutes), distance (km), and normalized risk score for a node path."""
    if len(path) < 2:
        return {"eta_min": 0.0, "distance_km": 0.0, "risk_score": 0.0}

    total_min = 0.0
    total_km = 0.0
    max_ratio = 0.0
    for u, v in zip(path[:-1], path[1:]):
        data = graph[u][v]
        total_min += float(data["weight"])
        total_km += float(data["distance_km"])
        ratio = float(data["current_depth_m"]) / max(float(data["max_safe_depth_m"]), 0.1)
        if ratio > max_ratio:
            max_ratio = ratio

    return {
        "eta_min": round(total_min, 2),
        "distance_km": round(total_km, 2),
        "risk_score": round(min(1.0, max_ratio), 3),
    }
