import { useEffect, useRef } from "react";
import L from "leaflet";
import type { DispatchItem, MapEdge, MapNode, VehicleItem } from "../../types/domain";

interface FloodLeafletMapProps {
  nodes: MapNode[];
  edges: MapEdge[];
  vehicles: VehicleItem[];
  dispatches: DispatchItem[];
}

const NODE_STYLE: Record<MapNode["node_type"], { fill: string; border: string; radius: number }> = {
  DEPOT: { fill: "#0284c7", border: "#bae6fd", radius: 8 },
  HOSPITAL: { fill: "#e11d48", border: "#fecdd3", radius: 8 },
  SHELTER: { fill: "#d97706", border: "#fde68a", radius: 8 },
  SUPPLIER: { fill: "#7c3aed", border: "#ddd6fe", radius: 7 },
  JUNCTION: { fill: "#475569", border: "#cbd5e1", radius: 5 },
};

function parseRoute(jsonStr: string): string[] {
  try {
    const parsed = JSON.parse(jsonStr);
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function FloodLeafletMap({
  nodes,
  edges,
  vehicles,
  dispatches,
}: FloodLeafletMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const overlayRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: [13.003, 80.215],
      zoom: 12,
      zoomControl: true,
    });

    // Optional OpenStreetMap tiles; dark slate grid canvas stays usable when offline
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
    }).addTo(map);

    const overlay = L.layerGroup().addTo(map);
    mapRef.current = map;
    overlayRef.current = overlay;

    const resizeObserver = new ResizeObserver(() => {
      map.invalidateSize();
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      map.remove();
      mapRef.current = null;
      overlayRef.current = null;
    };
  }, []);

  useEffect(() => {
    const layer = overlayRef.current;
    if (!layer) return;
    layer.clearLayers();

    const nodeMap = new Map(nodes.map((n) => [n.id, n]));

    // 1. Decorative flood inundation rings (non-interactive)
    for (const node of nodes) {
      if (node.flood_depth_m >= 0.22) {
        L.circle([node.lat, node.lng], {
          radius: Math.min(950, 160 + node.flood_depth_m * 420),
          color: "#0284c7",
          fillColor: "#0ea5e9",
          fillOpacity: Math.min(0.36, 0.08 + node.flood_depth_m * 0.2),
          weight: 1,
          interactive: false,
        }).addTo(layer);
      }
    }

    // 2. Road corridors (deduplicate bidirectional pairs)
    const drawnPairs = new Set<string>();
    for (const edge of edges) {
      const pairKey = [edge.from_node_id, edge.to_node_id].sort().join("::");
      if (drawnPairs.has(pairKey)) continue;
      drawnPairs.add(pairKey);

      const u = nodeMap.get(edge.from_node_id);
      const v = nodeMap.get(edge.to_node_id);
      if (!u || !v) continue;

      const color =
        edge.status === "CLOSED"
          ? "#ef4444"
          : edge.status === "WATERLOGGED"
            ? "#f59e0b"
            : "#22c55e";
      const dashArray =
        edge.status === "CLOSED" ? "3 6" : edge.status === "WATERLOGGED" ? "8 4" : undefined;

      L.polyline(
        [
          [u.lat, u.lng],
          [v.lat, v.lng],
        ],
        {
          color,
          weight: edge.status === "CLOSED" ? 4 : 3,
          opacity: edge.status === "CLOSED" ? 0.95 : 0.78,
          dashArray,
        }
      )
        .bindTooltip(
          `${edge.road_name} · ${edge.status} · Depth ${edge.current_depth_m.toFixed(2)}m / Safe ${edge.max_safe_depth_m.toFixed(2)}m (${edge.distance_km} km)`
        )
        .addTo(layer);
    }

    // 3. Backup routes (dashed indigo) drawn underneath primary routes
    for (const disp of dispatches) {
      if (disp.status === "REJECTED" || disp.status === "DELIVERED") continue;
      const backupIds = parseRoute(disp.backup_route_json);
      const backupCoords = backupIds
        .map((id) => nodeMap.get(id))
        .filter((n): n is MapNode => Boolean(n))
        .map((n) => [n.lat, n.lng] as [number, number]);
      if (backupCoords.length >= 2) {
        L.polyline(backupCoords, {
          color: "#818cf8",
          weight: 3,
          opacity: 0.75,
          dashArray: "6 6",
        })
          .bindTooltip(`Backup Route · ${disp.id} (${backupIds.join(" → ")})`)
          .addTo(layer);
      }

      const primaryIds = parseRoute(disp.primary_route_json);
      const primaryCoords = primaryIds
        .map((id) => nodeMap.get(id))
        .filter((n): n is MapNode => Boolean(n))
        .map((n) => [n.lat, n.lng] as [number, number]);
      if (primaryCoords.length >= 2) {
        const isRerouted = disp.status === "REROUTED" || disp.reroute_count > 0;
        L.polyline(primaryCoords, {
          color: isRerouted ? "#e879f9" : "#38bdf8",
          weight: 5,
          opacity: 0.92,
        })
          .bindTooltip(
            `Primary Route · ${disp.id} [${disp.status}] · ETA ${disp.eta_min}m · Risk ${disp.risk_score.toFixed(2)}`
          )
          .addTo(layer);
      }
    }

    // 4. Facility & junction nodes
    for (const node of nodes) {
      const st = NODE_STYLE[node.node_type];
      const occNote = node.capacity > 0 ? ` · Occ ${node.occupancy}/${node.capacity}` : "";
      L.circleMarker([node.lat, node.lng], {
        radius: st.radius,
        color: st.border,
        weight: 2,
        fillColor: st.fill,
        fillOpacity: 1,
      })
        .bindTooltip(
          `${node.name} [${node.node_type}] · Flood ${node.flood_depth_m.toFixed(2)}m${occNote} · Plus ${node.plus_code}`
        )
        .addTo(layer);
    }

    // 5. Fleet vehicle markers
    for (const veh of vehicles) {
      const fill =
        veh.status === "EN_ROUTE"
          ? "#eab308"
          : veh.status === "LOADING"
            ? "#38bdf8"
            : "#14b8a6";
      L.circleMarker([veh.lat, veh.lng], {
        radius: 6,
        color: "#020617",
        weight: 2,
        fillColor: fill,
        fillOpacity: 1,
      })
        .bindTooltip(
          `${veh.callsign} (${veh.vehicle_type}) · ${veh.status} · Wading ${veh.max_wading_m}m · Fuel ${veh.fuel_pct}%`
        )
        .addTo(layer);
    }

    // Keep decorative vector paths out of keyboard tab order while preserving hover tooltips
    // and keeping Leaflet zoom/attribution/pan controls keyboard-accessible.
    const overlayPane = mapRef.current?.getPanes().overlayPane;
    if (overlayPane) {
      overlayPane.querySelectorAll("svg, path").forEach((el) => {
        el.setAttribute("tabindex", "-1");
        el.setAttribute("focusable", "false");
        el.setAttribute("aria-hidden", "true");
      });
    }
  }, [nodes, edges, vehicles, dispatches]);

  const openRoads = edges.filter((e) => e.status === "OPEN").length / 2;
  const waterloggedRoads = edges.filter((e) => e.status === "WATERLOGGED").length / 2;
  const closedRoads = edges.filter((e) => e.status === "CLOSED").length / 2;

  return (
    <section
      aria-label="Tactical Flood & Logistics Map"
      className="rounded-lg border border-slate-800 bg-slate-900 overflow-hidden shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-slate-900 px-3 py-2 text-xs">
        <div className="font-semibold uppercase tracking-wider text-slate-200">
          Live Operations Map · Chennai Adyar Basin
        </div>
        <div className="flex items-center gap-3 text-[11px] font-mono text-slate-300">
          <span>Open: {Math.round(openRoads)}</span>
          <span className="text-amber-300">Waterlogged: {Math.round(waterloggedRoads)}</span>
          <span className="text-red-300">Closed: {Math.round(closedRoads)}</span>
        </div>
      </div>

      <div
        ref={containerRef}
        aria-label="Chennai Adyar Flood Response Tactical Map"
        className="h-[320px] sm:h-[400px] lg:h-[520px] xl:h-[580px] w-full bg-slate-950"
      />

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-slate-800 bg-slate-900/95 px-3 py-2 text-[11px] text-slate-300">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-sky-600 border border-sky-200" aria-hidden="true" /> Depot
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-rose-600 border border-rose-200" aria-hidden="true" /> Hospital
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-amber-600 border border-amber-200" aria-hidden="true" /> Shelter
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-violet-600 border border-violet-200" aria-hidden="true" /> Supplier
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-teal-500 border border-slate-950" aria-hidden="true" /> Vehicle
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-emerald-500" aria-hidden="true" /> Open
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 border-t-2 border-dashed border-amber-400" aria-hidden="true" /> Waterlogged
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 border-t-2 border-dotted border-red-500" aria-hidden="true" /> Closed
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1 w-4 bg-sky-400" aria-hidden="true" /> Primary Route
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 border-t-2 border-dashed border-indigo-400" aria-hidden="true" /> Backup Route
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1 w-4 bg-fuchsia-400" aria-hidden="true" /> Rerouted
        </span>
      </div>
    </section>
  );
}
