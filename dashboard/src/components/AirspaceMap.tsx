// The airspace map: Esri dark gray tiles, no-fly zones, receivers, filed routes
// (dashed), and one dot per aircraft coloured by the label Python gave its
// latest report, with a 60 s trail. Hovering a dot shows ID, label, position.
// This component only draws; the page decides which time `t` to show.

import { useMemo } from "react";
import L from "leaflet";
import { Circle, CircleMarker, MapContainer, Marker, Pane, Polyline, TileLayer, Tooltip } from "react-leaflet";
import "leaflet/dist/leaflet.css";

import type { Label, MapLayers, Replay, Report } from "../data/types";
import { LABEL_HEX, LABEL_TEXT } from "../labels";
import type { AircraftState } from "../playback";

const ZONE_RED = "#f43f5e";
const NEUTRAL = "#93a4bd";

// Small plane glyph at the centre of each no-fly zone (airports), with its name.
const zoneIcon = (name: string) =>
  L.divIcon({
    className: "st-map-glyph",
    iconSize: [60, 20],
    iconAnchor: [9, 10],
    html: `<div class="flex items-center gap-1 text-[10px] font-mono" style="color:${ZONE_RED}">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" opacity="0.85">
        <path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5l8 2.5z"/>
      </svg>${name}</div>`,
  });

// Receiver: a small antenna diamond with its id.
const receiverIcon = (id: string) =>
  L.divIcon({
    className: "st-map-glyph",
    iconSize: [50, 14],
    iconAnchor: [5, 7],
    html: `<div class="flex items-center gap-1 font-mono text-[9px]" style="color:${NEUTRAL}">
      <span style="width:8px;height:8px;transform:rotate(45deg);border:1.5px solid ${NEUTRAL};background:#0b1220"></span>${id}</div>`,
  });

// Attacked drone: white dashed square around the dot (styled in index.css).
const victimIcon = L.divIcon({ className: "st-victim", iconSize: [26, 26], iconAnchor: [13, 13], html: "" });

/** Split a trail into runs of the same label so each run gets its label's colour. */
function trailRuns(trail: Report[]): { label: Label; points: [number, number][] }[] {
  const runs: { label: Label; points: [number, number][] }[] = [];
  for (let i = 0; i < trail.length; i++) {
    const r = trail[i];
    const p: [number, number] = [r.lat!, r.lon!];
    const last = runs[runs.length - 1];
    if (last && last.label === r.label) {
      last.points.push(p);
    } else {
      // start a new run from the previous point so the line has no gap
      const prev = trail[i - 1];
      runs.push({ label: r.label, points: prev ? [[prev.lat!, prev.lon!], p] : [p] });
    }
  }
  return runs;
}

// Basemap: Esri's keyless World Dark Gray canvas (base + faint labels).
// We don't use CARTO: its raster tiles need an API key since 25 Sep 2026.
// Esri's terms require the attribution below to stay visible on the map
// (styled in index.css: .leaflet-control-attribution).
const ESRI_CANVAS = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas";
const ESRI_ATTRIBUTION =
  'Powered by <a href="https://www.esri.com" target="_blank" rel="noreferrer">Esri</a> | ' +
  "Esri, HERE, Garmin, &copy; OpenStreetMap contributors, and the GIS user community";

function BaseTiles() {
  return (
    <>
      <TileLayer
        url={`${ESRI_CANVAS}/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}`}
        attribution={ESRI_ATTRIBUTION}
        maxZoom={16}
        className="st-tiles-dim"
      />
      <TileLayer url={`${ESRI_CANVAS}/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}`} maxZoom={16} opacity={0.4} />
    </>
  );
}

const fmt = (x: number | null, d = 5) => (x === null ? "n/a" : x.toFixed(d));

export function AirspaceMap({ layers, replay, aircraft, labels, highlightId, fit = "traffic" }: {
  layers: MapLayers;
  /** A replay, or the live feed's buffer: reports frame the map, routes are drawn. */
  replay: Pick<Replay, "reports" | "routes">;
  aircraft: AircraftState[];
  labels?: Record<Label, string>;
  /** ID of the attacked drone, marked with a white dashed square. */
  highlightId?: string;
  /** "traffic": frame the reports and receivers; "bbox": the whole Dubai box (live aircraft). */
  fit?: "traffic" | "bbox";
}) {
  // Frame the map once, when it loads (later changes to `replay` don't move it).
  const bounds = useMemo(() => {
    if (fit === "bbox") {
      return L.latLngBounds([layers.bbox.lat[0], layers.bbox.lon[0]], [layers.bbox.lat[1], layers.bbox.lon[1]]);
    }
    const pts: [number, number][] = layers.receivers.map((r) => [r.lat, r.lon]);
    for (const r of replay.reports) if (r.lat !== null && r.lon !== null) pts.push([r.lat, r.lon]);
    return L.latLngBounds(pts);
  }, [layers, replay, fit]);

  return (
    <MapContainer
      bounds={bounds}
      boundsOptions={{ padding: [24, 24] }}
      className="st-map h-full w-full"
      attributionControl
    >
      <BaseTiles />

      {/* No-fly zones: red dashed ring with a faint fill. */}
      {layers.no_fly_zones.map((z) => (
        <Circle
          key={z.name}
          center={[z.lat, z.lon]}
          radius={z.radius_m}
          pathOptions={{ color: ZONE_RED, weight: 1.5, dashArray: "5 5", fillColor: ZONE_RED, fillOpacity: 0.08 }}
        >
          <Tooltip sticky className="st-tooltip">
            <b>{z.name}</b> no-fly zone · {z.radius_m / 1000} km radius
          </Tooltip>
        </Circle>
      ))}
      {layers.no_fly_zones.map((z) => (
        <Marker key={`${z.name}-icon`} position={[z.lat, z.lon]} icon={zoneIcon(z.name)} interactive={false} />
      ))}

      {/* Receivers: dashed coverage ring and a marker. */}
      {layers.receivers.map((r) => (
        <Circle
          key={r.id}
          center={[r.lat, r.lon]}
          radius={r.range_m}
          pathOptions={{ color: NEUTRAL, weight: 1, opacity: 0.45, dashArray: "3 5", fillColor: NEUTRAL, fillOpacity: 0.03 }}
          interactive={false}
        />
      ))}
      {layers.receivers.map((r) => (
        <Marker key={`${r.id}-icon`} position={[r.lat, r.lon]} icon={receiverIcon(r.id)}>
          <Tooltip direction="top" offset={[0, -6]} className="st-tooltip">
            Receiver <b>{r.id}</b> · {r.range_m / 1000} km range
          </Tooltip>
        </Marker>
      ))}

      {/* Filed routes: thin dashed lines. */}
      {Object.entries(replay.routes).map(([id, route]) => (
        <Polyline
          key={id}
          positions={route.points}
          pathOptions={{ color: "#c7d2e0", weight: 1.2, opacity: 0.35, dashArray: "4 6" }}
          interactive={false}
        />
      ))}

      {/* Trails sit in their own pane so they always draw under the dots. */}
      <Pane name="trails" style={{ zIndex: 410 }}>
        {aircraft.flatMap((a) =>
          trailRuns(a.trail).map((run, i) => (
            <Polyline
              key={`${a.key}-${i}`}
              positions={run.points}
              pathOptions={{ color: LABEL_HEX[run.label], weight: 2, opacity: 0.55, lineCap: "round" }}
              interactive={false}
            />
          )),
        )}
      </Pane>

      <Pane name="aircraft" style={{ zIndex: 420 }}>
        {/* White dashed square on the attacked drone itself. The attacker's own
            transmitter, when split out, has its hollow dashed dot instead. */}
        {aircraft
          .filter((a) => a.id === highlightId && a.transmitter === "aircraft")
          .map((a) => (
            <Marker
              key={`${a.key}-victim`}
              position={[a.current.lat!, a.current.lon!]}
              icon={victimIcon}
              interactive={false}
              keyboard={false}
            />
          ))}
        {aircraft.map((a) => {
          const r = a.current;
          const colour = LABEL_HEX[r.label];
          // A second transmitter using the victim's ID: hollow dot with a dashed outline.
          const style =
            a.transmitter === "attacker"
              ? { color: colour, weight: 2, dashArray: "2 2", fillColor: colour, fillOpacity: 0.3 }
              : { color: "#060a12", weight: 2, fillColor: colour, fillOpacity: 1 };
          return (
            <CircleMarker key={a.key} center={[r.lat!, r.lon!]} radius={6} pathOptions={style}>
              <Tooltip direction="top" offset={[0, -8]} className="st-tooltip">
                <div className="font-mono">
                  <div className="text-ink-100">
                    <b>{a.id}</b> <span className="text-ink-500">{a.callsign}</span>
                  </div>
                  {a.transmitter === "attacker" && (
                    <div className="text-ink-300">attacker's transmitter using this ID (ground truth)</div>
                  )}
                  <div style={{ color: colour }}>{labels?.[r.label] ?? LABEL_TEXT[r.label]}</div>
                  <div className="text-ink-300">
                    {fmt(r.lat)}, {fmt(r.lon)}
                    {r.alt !== null && <span className="text-ink-500"> · {fmt(r.alt, 0)} m</span>}
                  </div>
                </div>
              </Tooltip>
            </CircleMarker>
          );
        })}
      </Pane>
    </MapContainer>
  );
}
