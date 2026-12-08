import { useEffect, useRef } from "react";
import L from "leaflet";
import type { DispatchItem, MapEdge, MapNode, VehicleItem } from "../../types/domain";

interface FloodLeafletMapProps {
  nodes: MapNode[];
  edges: MapEdge[];
  vehicles: VehicleItem[];
  dispatches: DispatchItem[];
}

const NODE_COLORS: Record<MapNode["node_type"], string> = {
  DEPOT: "#38bdf8",
  HOSPITAL: "#f43f5e",
  SHELTER: "#f59e0b",
  SUPPLIER: "#a855f7",
  JUNCTION: "#94a3b8",
};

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
      center: [13.005, 80.22],
      zoom: 12,
      zoomControl: true,
    });

    // Optional OpenStreetMap tiles (map stays usable with dark grid background if offline)
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
    }).addTo(map);

    const overlay = L.layerGroup().addTo(map);
    mapRef.current = map;
    overlayRef.current = overlay;

    return () => {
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

    // Draw road corridors (deduplicate reverse direction for visual clarity)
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
        edge.status === "CLOSED" ? "4 6" : edge.status === "WATERLOGGED" ? "8 4" : undefined;

      L.polyline(
        [
          [u.lat, u.lng],
          [v.lat, v.lng],
        ],
        {
          color,
          weight: edge.status === "CLOSED" ? 4 : 3,
          opacity: 0.85,
          dashArray,
        }
      )
        .bindTooltip(`${edge.road_name} (${edge.status} · ${edge.current_depth_m.toFixed(2)}m)`)
        .addTo(layer);
    }

    // Draw active/staged NetworkX dispatch routes
    for (const disp of dispatches) {
      if (disp.status === "REJECTED" || disp.status === "DELIVERED") continue;
      try {
        const routeIds = JSON.parse(disp.primary_route_json) as string[];
        const latlngs = routeIds
          .map((id) => nodeMap.get(id))
          .filter((n): n is MapNode => Boolean(n))
          .map((n) => [n.lat, n.lng] as [number, number]);
        if (latlngs.length >= 2) {
          L.polyline(latlngs, {
            color: disp.status === "REROUTED" ? "#e879f9" : "#38bdf8",
            weight: 6,
            opacity: 0.75,
          })
            .bindTooltip(`Dispatch ${disp.id} (${disp.status} · ETA ${disp.eta_min}m)`)
            .addTo(layer);
        }
      } catch {
        // Ignore malformed route JSON
      }
    }

    // Draw flood zone rings & nodes
    for (const node of nodes) {
      if (node.flood_depth_m >= 0.25) {
        L.circle([node.lat, node.lng], {
          radius: Math.min(900, 180 + node.flood_depth_m * 420),
          color: "#0ea5e9",
          fillColor: "#0284c7",
          fillOpacity: Math.min(0.45, 0.1 + node.flood_depth_m * 0.22),
          weight: 1,
          interactive: false,
        }).addTo(layer);
      }

      L.circleMarker([node.lat, node.lng], {
        radius: node.node_type === "JUNCTION" ? 5 : 8,
        color: "#0f172a",
        weight: 2,
        fillColor: NODE_COLORS[node.node_type],
        fillOpacity: 1,
      })
        .bindTooltip(
          `${node.name} [${node.node_type}] · Flood: ${node.flood_depth_m.toFixed(2)}m · Plus Code: ${node.plus_code}`
        )
        .addTo(layer);
    }

    // Draw fleet vehicles
    for (const veh of vehicles) {
      L.circleMarker([veh.lat, veh.lng], {
        radius: 6,
        color: "#ffffff",
        weight: 2,
        fillColor: veh.status === "EN_ROUTE" ? "#eab308" : "#14b8a6",
        fillOpacity: 1,
      })
        .bindTooltip(`${veh.callsign} (${veh.vehicle_type}) · ${veh.status} · Fuel ${veh.fuel_pct}%`)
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

  return (
    <div className="relative rounded-lg border border-slate-800 bg-slate-900 overflow-hidden">
      <div
        ref={containerRef}
        aria-label="Chennai Adyar Flood Response Tactical Map"
        className="h-[460px] w-full bg-slate-950"
      />
      <div className="flex flex-wrap items-center gap-3 border-t border-slate-800 bg-slate-900/95 px-3 py-2 text-xs text-slate-300">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" aria-hidden="true" /> Open Road
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-amber-500" aria-hidden="true" /> Waterlogged
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-red-500" aria-hidden="true" /> Closed
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-sky-400" aria-hidden="true" /> Primary Route
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-fuchsia-400" aria-hidden="true" /> Rerouted
        </span>
      </div>
    </div>
  );
}
