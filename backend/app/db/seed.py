"""Deterministic flood emergency seed dataset (Chennai Adyar River Basin)."""

from __future__ import annotations

from app.db.database import DatabaseManager, utc_now_iso
from app.utils.plus_code import encode_plus_code

DEFAULT_SCENARIO_ID = "flood-adyar-01"


async def seed_default_scenario(
    db: DatabaseManager,
    *,
    llm_mode: str = "off",
    force_reset: bool = False,
) -> str:
    """Seed the default flood scenario idempotently or reset it cleanly."""
    async with db.transaction() as conn:
        cursor = await conn.execute(
            "SELECT id FROM scenarios WHERE id = ?",
            (DEFAULT_SCENARIO_ID,),
        )
        exists = await cursor.fetchone()
        if exists is not None and not force_reset:
            return DEFAULT_SCENARIO_ID

        if exists is not None and force_reset:
            await conn.execute(
                "DELETE FROM scenarios WHERE id = ?",
                (DEFAULT_SCENARIO_ID,),
            )
            await conn.execute("DELETE FROM idempotency_records")

        now = utc_now_iso()
        await conn.execute(
            """
            INSERT INTO scenarios (id, name, region_name, status, tick_count, rainfall_mm_hr, llm_mode, llm_tokens_used, created_at)
            VALUES (?, ?, ?, 'READY', 0, 42.0, ?, 0, ?)
            """,
            (
                DEFAULT_SCENARIO_ID,
                "Operation Adyar Lifeline",
                "Chennai Adyar River Basin",
                llm_mode,
                now,
            ),
        )

        # 14 realistic nodes across Chennai Adyar Basin
        nodes = [
            # (id, name, node_type, lat, lng, elevation_m, flood_depth_m, drainage_rate, capacity, occupancy)
            ("DEPOT-GUINDY", "Guindy Central Relief Depot", "DEPOT", 13.0067, 80.2206, 12.5, 0.05, 0.08, 1000, 0),
            ("DEPOT-TNAGAR", "T.Nagar North Hub", "DEPOT", 13.0418, 80.2341, 10.0, 0.10, 0.06, 800, 0),
            ("DEPOT-TAMBARAM", "Tambaram South Staging", "DEPOT", 12.9249, 80.1000, 18.0, 0.02, 0.10, 1200, 0),
            ("HOSP-ADYAR", "Adyar General Hospital", "HOSPITAL", 13.0012, 80.2565, 6.2, 0.25, 0.04, 300, 210),
            ("HOSP-MYLAPORE", "Mylapore Trauma Center", "HOSPITAL", 13.0339, 80.2619, 8.5, 0.12, 0.05, 250, 140),
            ("SHELTER-VELACHERY", "Velachery Relief Camp", "SHELTER", 12.9815, 80.2180, 3.8, 0.45, 0.02, 400, 360),
            ("SHELTER-SAIDAPET", "Saidapet Riverside Shelter", "SHELTER", 13.0213, 80.2231, 3.2, 0.55, 0.02, 350, 310),
            ("SHELTER-KOTTUR", "Kotturpuram School Camp", "SHELTER", 13.0169, 80.2414, 4.0, 0.40, 0.03, 300, 240),
            ("SUP-REDCROSS", "Red Cross Chennai Hub", "SUPPLIER", 13.0524, 80.2508, 11.0, 0.08, 0.07, 0, 0),
            ("SUP-AKSHAYA", "Akshaya Relief Kitchen", "SUPPLIER", 12.9698, 80.2432, 9.2, 0.15, 0.05, 0, 0),
            ("SUP-PHARMACOLD", "PharmaCold MedSupply", "SUPPLIER", 13.0285, 80.1850, 14.0, 0.04, 0.08, 0, 0),
            ("JUNC-MADHYA", "Madhya Kailash Junction", "JUNCTION", 13.0055, 80.2495, 5.5, 0.28, 0.04, 0, 0),
            ("JUNC-KATHIPARA", "Kathipara Cloverleaf", "JUNCTION", 13.0068, 80.2015, 11.5, 0.08, 0.07, 0, 0),
            ("JUNC-TARAMANI", "Taramani Link Road", "JUNCTION", 12.9860, 80.2430, 5.0, 0.30, 0.03, 0, 0),
        ]

        for nid, name, ntype, lat, lng, elev, depth, drain, cap, occ in nodes:
            await conn.execute(
                """
                INSERT INTO map_nodes (
                    id, scenario_id, name, node_type, lat, lng, plus_code,
                    elevation_m, flood_depth_m, drainage_rate, capacity, occupancy
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    nid,
                    DEFAULT_SCENARIO_ID,
                    name,
                    ntype,
                    lat,
                    lng,
                    encode_plus_code(lat, lng),
                    elev,
                    depth,
                    drain,
                    cap,
                    occ,
                ),
            )

        # 11 undirected road corridors inserted as 22 directed edges (redundant alternate routes)
        corridors = [
            ("E01", "DEPOT-GUINDY", "JUNC-KATHIPARA", "GST Road North", 2.2, 5.0, 0.70, 0.07),
            ("E02", "JUNC-KATHIPARA", "DEPOT-TAMBARAM", "GST Highway South", 13.5, 18.0, 0.80, 0.05),
            ("E03", "DEPOT-GUINDY", "SHELTER-SAIDAPET", "Saidapet Causeway", 1.8, 5.0, 0.62, 0.35),
            ("E04", "SHELTER-SAIDAPET", "DEPOT-TNAGAR", "Anna Salai North", 2.6, 7.0, 0.65, 0.30),
            ("E05", "DEPOT-GUINDY", "SHELTER-KOTTUR", "Sardar Patel West", 2.5, 6.0, 0.65, 0.25),
            ("E06", "SHELTER-KOTTUR", "JUNC-MADHYA", "Kotturpuram Bridge", 1.5, 4.0, 0.58, 0.38),
            ("E07", "JUNC-MADHYA", "HOSP-ADYAR", "Adyar Bridge Road", 1.2, 4.0, 0.72, 0.26),
            ("E08", "JUNC-MADHYA", "JUNC-TARAMANI", "OMR North Corridor", 2.4, 6.0, 0.75, 0.28),
            ("E09", "JUNC-TARAMANI", "SHELTER-VELACHERY", "Velachery Bypass East", 2.9, 7.0, 0.68, 0.36),
            ("E10", "DEPOT-GUINDY", "SHELTER-VELACHERY", "Velachery Main Road", 3.1, 8.0, 0.60, 0.32),
            ("E11", "JUNC-KATHIPARA", "SHELTER-VELACHERY", "Inner Ring Road South", 4.2, 9.0, 0.85, 0.18),
            ("E12", "DEPOT-TNAGAR", "HOSP-MYLAPORE", "Luz Church Road", 3.3, 8.0, 0.75, 0.12),
            ("E13", "HOSP-MYLAPORE", "HOSP-ADYAR", "Santhome Coastal Link", 3.8, 9.0, 0.70, 0.20),
            ("E14", "DEPOT-TNAGAR", "SUP-REDCROSS", "Egmore Relief Link", 2.4, 6.0, 0.80, 0.09),
            ("E15", "SUP-AKSHAYA", "JUNC-TARAMANI", "Perungudi Feeder", 2.0, 5.0, 0.75, 0.22),
            ("E16", "SUP-PHARMACOLD", "JUNC-KATHIPARA", "Mount Poonamallee Link", 3.0, 7.0, 0.85, 0.06),
            ("E17", "DEPOT-TAMBARAM", "SHELTER-VELACHERY", "Tambaram-Velachery Radial", 7.5, 12.0, 0.80, 0.10),
        ]

        for cid, u, v, road_name, dist_km, travel_min, max_safe, depth in corridors:
            status = "CLOSED" if depth >= max_safe else ("WATERLOGGED" if depth >= max_safe * 0.65 else "OPEN")
            await conn.execute(
                """
                INSERT INTO map_edges (
                    id, scenario_id, from_node_id, to_node_id, road_name,
                    distance_km, base_travel_min, max_safe_depth_m, current_depth_m, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (f"{cid}-FWD", DEFAULT_SCENARIO_ID, u, v, road_name, dist_km, travel_min, max_safe, depth, status),
            )
            await conn.execute(
                """
                INSERT INTO map_edges (
                    id, scenario_id, from_node_id, to_node_id, road_name,
                    distance_km, base_travel_min, max_safe_depth_m, current_depth_m, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (f"{cid}-REV", DEFAULT_SCENARIO_ID, v, u, road_name, dist_km, travel_min, max_safe, depth, status),
            )

        inventory = [
            ("INV-G-WATER", "DEPOT-GUINDY", "WATER_CAN_20L", "WATER", 140, 0, 25, 0, 999),
            ("INV-G-MRE", "DEPOT-GUINDY", "MRE_FOOD_PACK", "FOOD", 180, 0, 30, 0, 999),
            ("INV-G-TRAUMA", "DEPOT-GUINDY", "TRAUMA_KIT", "MEDICAL", 45, 0, 10, 0, 120),
            ("INV-G-INSULIN", "DEPOT-GUINDY", "INSULIN_COLD_BOX", "COLD_CHAIN", 24, 0, 6, 1, 25),
            ("INV-T-WATER", "DEPOT-TNAGAR", "WATER_CAN_20L", "WATER", 90, 0, 20, 0, 999),
            ("INV-T-MRE", "DEPOT-TNAGAR", "MRE_FOOD_PACK", "FOOD", 120, 0, 25, 0, 999),
            ("INV-T-INSULIN", "DEPOT-TNAGAR", "INSULIN_COLD_BOX", "COLD_CHAIN", 14, 0, 5, 1, 25),
            ("INV-S-WATER", "DEPOT-TAMBARAM", "WATER_CAN_20L", "WATER", 220, 0, 30, 0, 999),
            ("INV-S-TRAUMA", "DEPOT-TAMBARAM", "TRAUMA_KIT", "MEDICAL", 75, 0, 15, 0, 120),
        ]
        for iid, depot, sku, cat, avail, res, thresh, cold, max_t in inventory:
            await conn.execute(
                """
                INSERT INTO inventory_items (
                    id, scenario_id, depot_node_id, sku, category,
                    qty_available, qty_reserved, min_threshold, is_cold_chain, max_transit_min
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (iid, DEFAULT_SCENARIO_ID, depot, sku, cat, avail, res, thresh, cold, max_t),
            )

        suppliers = [
            ("SUP-01", "SUP-REDCROSS", "Red Cross Chennai Hub", "NGO", "TRAUMA_KIT", 80, 0.0, 20),
            ("SUP-02", "SUP-AKSHAYA", "Akshaya Relief Kitchen", "NGO", "MRE_FOOD_PACK", 400, 0.0, 25),
            ("SUP-03", "SUP-PHARMACOLD", "PharmaCold MedSupply", "WHOLESALER", "INSULIN_COLD_BOX", 60, 450.0, 30),
        ]
        for sid, nid, name, stype, sku, qty, cost, lead in suppliers:
            await conn.execute(
                """
                INSERT INTO suppliers (
                    id, scenario_id, node_id, name, supplier_type,
                    sku, qty_available, unit_cost_inr, lead_time_min
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (sid, DEFAULT_SCENARIO_ID, nid, name, stype, sku, qty, cost, lead),
            )

        vehicles = [
            ("VEH-BOAT-01", "BOAT-01", "RESCUE_BOAT", "DEPOT-GUINDY", 13.0067, 80.2206, 600, 2.50, 92.0, 0, "IDLE"),
            ("VEH-TRUCK-01", "TRUCK-01", "HIGH_CLEARANCE_TRUCK", "DEPOT-GUINDY", 13.0067, 80.2206, 2000, 0.85, 88.0, 1, "IDLE"),
            ("VEH-AMB-01", "AMB-01", "AMBULANCE", "DEPOT-TNAGAR", 13.0418, 80.2341, 450, 0.45, 95.0, 1, "IDLE"),
            ("VEH-TRUCK-02", "TRUCK-02", "HIGH_CLEARANCE_TRUCK", "DEPOT-TAMBARAM", 12.9249, 80.1000, 2200, 0.85, 90.0, 0, "IDLE"),
            ("VEH-DRONE-01", "DRONE-01", "CARGO_DRONE", "DEPOT-GUINDY", 13.0067, 80.2206, 25, 9.99, 100.0, 1, "IDLE"),
        ]
        for vid, callsign, vtype, nid, lat, lng, cap_kg, wading, fuel, cold, status in vehicles:
            await conn.execute(
                """
                INSERT INTO vehicles (
                    id, scenario_id, callsign, vehicle_type, current_node_id,
                    lat, lng, capacity_kg, max_wading_m, fuel_pct, cold_chain_capable, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (vid, DEFAULT_SCENARIO_ID, callsign, vtype, nid, lat, lng, cap_kg, wading, fuel, cold, status),
            )

        incidents = [
            (
                "INC-SEED-01",
                DEFAULT_SCENARIO_ID,
                "trace-seed-01",
                "SHELTER-VELACHERY",
                "SEED",
                "Velachery camp water rising rapidly; 12 diabetic patients urgently need cold-chain insulin boxes.",
                "COLD_CHAIN",
                92,
                "P0",
                12,
                "INSULIN_COLD_BOX",
                8,
                "NEW",
                now,
            ),
            (
                "INC-SEED-02",
                DEFAULT_SCENARIO_ID,
                "trace-seed-02",
                "SHELTER-SAIDAPET",
                "SEED",
                "Saidapet riverside shelter cut off; 120 evacuees need potable drinking water cans.",
                "WATER",
                78,
                "P1",
                120,
                "WATER_CAN_20L",
                30,
                "NEW",
                now,
            ),
        ]
        for row in incidents:
            await conn.execute(
                """
                INSERT INTO incidents (
                    id, scenario_id, trace_id, node_id, source_type, raw_text,
                    category, severity_score, priority, affected_count,
                    needed_sku, needed_qty, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                row,
            )

        await conn.execute(
            """
            INSERT INTO audit_logs (
                id, scenario_id, trace_id, actor, action, entity_type, entity_id, details_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "AUD-SEED-01",
                DEFAULT_SCENARIO_ID,
                "trace-seed-00",
                "SYSTEM",
                "SCENARIO_SEEDED",
                "scenario",
                DEFAULT_SCENARIO_ID,
                '{"nodes": 14, "edges": 32, "vehicles": 5, "incidents": 2}',
                now,
            ),
        )

    return DEFAULT_SCENARIO_ID
