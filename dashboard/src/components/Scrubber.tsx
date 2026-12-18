// Replay timeline for the Attack lab: a draggable playhead over the replay's
// duration, the attack window shaded, markers for attack start / end / first
// caught, and one thin lane per victim transmitter coloured by the label the
// check engine gave each report. Click or drag to seek; arrow keys step 5 s
// (Shift: 30 s), Home/End jump to the ends.
//
// Everything drawn here is copied from the replay JSON; nothing is computed
// about whether the attack was caught.

import { useRef, type KeyboardEvent, type PointerEvent } from "react";

import type { Label } from "../data/types";
import { LABEL_HEX } from "../labels";
import { mmss } from "../format";

export interface Marker {
  t: number;
  text: string;
  colour: string;
  /** "above" the track (attack start/end) or "below" it (caught / not caught), so close markers don't overlap. */
  row: "above" | "below";
  /** Draw as a "not caught" pill instead of a line. */
  pill?: boolean;
}

export interface Lane {
  key: string;
  name: string;
  /** Label runs: [start, end) in replay seconds. */
  runs: { start: number; end: number; label: Label }[];
}

export function Scrubber({
  durationS,
  t,
  onSeek,
  markers,
  attackWindow,
  lanes,
}: {
  durationS: number;
  t: number;
  onSeek: (t: number) => void;
  markers: Marker[];
  attackWindow?: [number, number];
  lanes: Lane[];
}) {
  const trackRef = useRef<HTMLDivElement>(null);
  const pct = (x: number) => `${(Math.max(0, Math.min(x, durationS)) / durationS) * 100}%`;

  // Replay time under the pointer.
  const timeAt = (clientX: number) => {
    const box = trackRef.current!.getBoundingClientRect();
    return ((clientX - box.left) / box.width) * durationS;
  };
  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId); // keep dragging even off the bar
    onSeek(timeAt(e.clientX));
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) onSeek(timeAt(e.clientX));
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.shiftKey ? 30 : 5;
    const to: Record<string, number> = { ArrowLeft: t - step, ArrowRight: t + step, Home: 0, End: durationS };
    if (e.key in to) {
      e.preventDefault();
      onSeek(to[e.key]);
    }
  };

  // Marker text is centred on its line, except near the right edge.
  const flagAlign = (x: number) => (x / durationS > 0.85 ? "-translate-x-full" : "-translate-x-1/2");

  // Every row has the same two cells: the timeline, then a fixed-width name
  // column (used by the lanes), so all timelines line up with each other.
  const gridRow = "grid grid-cols-[minmax(0,1fr)_9.5rem] items-center gap-x-2";

  const row = (which: Marker["row"]) => (
    <div className={gridRow}>
      <div className="relative h-5">
        {markers
          .filter((m) => m.row === which)
          .map((m) => (
            <span
              key={m.text}
              className={`absolute whitespace-nowrap font-mono text-[10px] ${flagAlign(m.t)} ${
                which === "above" ? "bottom-0.5" : "top-0.5"
              } ${m.pill ? "rounded border px-1.5 uppercase tracking-wider" : ""}`}
              style={{
                left: pct(m.t),
                color: m.colour,
                ...(m.pill ? { borderColor: `${m.colour}80`, background: `${m.colour}1a` } : {}),
              }}
            >
              {m.text}
            </span>
          ))}
      </div>
      <span />
    </div>
  );

  return (
    <div className="select-none">
      {row("above")}

      {/* The bar itself: shaded attack window, marker lines, playhead. */}
      <div className={gridRow}>
        <div
          ref={trackRef}
          role="slider"
          tabIndex={0}
          aria-label="Replay time"
          aria-valuemin={0}
          aria-valuemax={Math.round(durationS)}
          aria-valuenow={Math.round(t)}
          aria-valuetext={`${mmss(t)} of ${mmss(durationS)}`}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onKeyDown={onKeyDown}
          className="relative h-7 cursor-pointer touch-none rounded border border-ink-700 bg-ink-950 outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
        >
          {attackWindow && (
            <div
              className="absolute inset-y-0 bg-suspicious/10"
              style={{ left: pct(attackWindow[0]), width: `calc(${pct(attackWindow[1])} - ${pct(attackWindow[0])})` }}
            />
          )}
          {/* Played part. */}
          <div className="absolute inset-y-0 left-0 bg-accent/10" style={{ width: pct(t) }} />
          {markers
            .filter((m) => !m.pill)
            .map((m) => (
              <div key={m.text} className="absolute inset-y-0 w-px" style={{ left: pct(m.t), background: m.colour }} />
            ))}
          {/* Playhead. */}
          <div
            className="pointer-events-none absolute inset-y-[-4px] w-0.5 -translate-x-1/2 bg-accent shadow-[0_0_6px_rgb(34_211_238/0.8)]"
            style={{ left: pct(t) }}
          />
        </div>
        <span />
      </div>

      {/* Victim lanes: the label of every report under the victim's ID. */}
      <div className="mt-1.5 space-y-1">
        {lanes.map((lane) => (
          <div key={lane.key} className={gridRow}>
            <div className="relative h-1.5 overflow-hidden rounded-sm bg-ink-850">
              {lane.runs.map((r, i) => (
                <div
                  key={i}
                  className="absolute inset-y-0"
                  style={{
                    left: pct(r.start),
                    width: `calc(${pct(r.end)} - ${pct(r.start)})`,
                    background: LABEL_HEX[r.label],
                  }}
                />
              ))}
              <div className="absolute inset-y-0 w-px bg-accent" style={{ left: pct(t) }} />
            </div>
            <span className="truncate font-mono text-[10px] text-ink-500" title={lane.name}>
              {lane.name}
            </span>
          </div>
        ))}
      </div>

      {row("below")}
    </div>
  );
}
