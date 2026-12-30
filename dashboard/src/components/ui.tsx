// Small shared building blocks: panels, stat tiles, label legend, load states.
import type { ReactNode } from "react";

import { dataSource } from "../data";
import type { AsyncState } from "../useAsync";
import type { Label } from "../data/types";
import { LABEL_HEX, LABEL_STYLE, LABEL_TEXT } from "../labels";

export function PageHeader({ title, sub }: { title: string; sub: string }) {
  return (
    <div className="mb-5">
      <h1 className="text-lg font-semibold tracking-wide text-ink-100">{title}</h1>
      <p className="mt-0.5 text-sm text-ink-300">{sub}</p>
    </div>
  );
}

export function Panel({ title, right, children, className = "" }: {
  title?: string;
  right?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-lg border border-ink-700 bg-ink-900/90 ${className}`}>
      {title && (
        <div className="flex items-center justify-between border-b border-ink-700 px-4 py-2.5">
          <h2 className="font-mono text-[11px] uppercase tracking-[0.18em] text-ink-300">{title}</h2>
          {right}
        </div>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Stat({ label, value, sub, tone = "text-ink-100" }: {
  label: string;
  value: ReactNode;
  sub?: string;
  tone?: string;
}) {
  return (
    <div className="rounded-lg border border-ink-700 bg-ink-900/90 px-4 py-3">
      <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-500">{label}</div>
      <div className={`mt-1 font-mono text-2xl font-semibold ${tone}`}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-ink-500">{sub}</div>}
    </div>
  );
}

export function LabelChip({ label, text }: { label: Label; text?: string }) {
  const s = LABEL_STYLE[label];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full bg-ink-850 px-2 py-0.5 text-xs ring-1 ${s.ring} ${s.text}`}>
      <span className={`h-2 w-2 rounded-full ${s.dot}`} />
      {text ?? LABEL_TEXT[label]}
    </span>
  );
}

export function Legend({ labels }: { labels?: Record<Label, string> }) {
  const order: Label[] = ["trusted", "trusted_consistent", "unknown", "suspicious"];
  return (
    <div className="flex flex-wrap gap-2">
      {order.map((l) => (
        <LabelChip key={l} label={l} text={labels?.[l]} />
      ))}
    </div>
  );
}

/** The attacked-drone marker (white dashed square, as .st-victim on the map), for legends. */
export function AttackedSwatch() {
  // SVG, not a CSS border: at this size a dashed border renders almost solid.
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" className="shrink-0" aria-hidden>
      <rect x="1" y="1" width="12" height="12" fill="none" stroke="#fff" strokeWidth="1.5" strokeDasharray="3 3" strokeDashoffset="1.5" />
    </svg>
  );
}

/**
 * One-line legend for map headers: coloured dot, text and the number of reports
 * with that label. Labels with no reports are dimmed. `attacked` adds the
 * attacked-drone marker.
 */
export function InlineLegend({ counts, attacked = false }: { counts: Record<Label, number>; attacked?: boolean }) {
  const order: Label[] = ["trusted", "trusted_consistent", "unknown", "suspicious"];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]">
      {order.map((l) => (
        <span
          key={l}
          className={`flex items-center gap-1.5 ${counts[l] === 0 ? "opacity-45" : ""}`}
          style={{ color: LABEL_HEX[l] }}
          title={counts[l] === 0 ? `No report here is ${LABEL_TEXT[l]}` : `${counts[l]} reports are ${LABEL_TEXT[l]}`}
        >
          <span className="h-1.5 w-1.5 rounded-full" style={{ background: LABEL_HEX[l] }} />
          {LABEL_TEXT[l]}
          <span className="font-mono tabular-nums">{counts[l].toLocaleString("en")}</span>
        </span>
      ))}
      {attacked && (
        <span className="flex items-center gap-1.5 text-ink-100">
          <AttackedSwatch />
          Attacked drone
        </span>
      )}
    </div>
  );
}

/** Small boxed label badge, as in the prototype's alert list. */
export function LabelBadge({ label }: { label: Label }) {
  const c = LABEL_HEX[label];
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[11px] font-medium"
      style={{ color: c, borderColor: `${c}66`, background: `${c}14` }}
    >
      <span className="h-1.5 w-1.5 rounded-full" style={{ background: c }} />
      {LABEL_TEXT[label]}
    </span>
  );
}

/** Marks results from the post-hoc same-timestamp rule (added after the headline). */
export function PostHocBadge({ title }: { title?: string }) {
  return (
    <span
      className="inline-block shrink-0 rounded border border-dashed border-ink-300/60 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-ink-300"
      title={title ?? "Added after the headline results; tested on fresh seeds"}
    >
      post-hoc
    </span>
  );
}

/** Neutral warning/caveat marker. Deliberately not amber: amber only means Unknown. */
export function NoteBadge({ children }: { children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1 rounded border border-ink-100/50 bg-ink-850 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-ink-100">
      <span aria-hidden>!</span>
      {children}
    </span>
  );
}

// ---------- loading / error / empty states ----------
// Neutral greys and the accent only: amber means Unknown and red means Suspicious,
// so neither is used for "the page is loading" or "a file is missing".

/** Loading placeholder: a pulsing panel the rough size of what is coming. */
export function LoadingState({ what = "data", tall = false }: { what?: string; tall?: boolean }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={`flex flex-col justify-center gap-3 rounded-lg border border-ink-700 bg-ink-900/60 p-5 ${tall ? "min-h-[clamp(360px,62vh,640px)]" : "min-h-32"}`}
    >
      <div className="flex items-center gap-2 font-mono text-xs text-ink-300">
        <span className="h-3 w-3 animate-spin rounded-full border-2 border-ink-700 border-t-accent" aria-hidden />
        Loading {what}…
      </div>
      <div className="space-y-2" aria-hidden>
        <div className="h-2 w-2/3 animate-pulse rounded bg-ink-850" />
        <div className="h-2 w-1/2 animate-pulse rounded bg-ink-850" />
      </div>
    </div>
  );
}

/** What to try when data doesn't load, depending on where it comes from. */
function errorHint(): string {
  return dataSource.kind === "api"
    ? "Check that the local API is running (python -m uvicorn skytrust.api.app:app) and that VITE_API_URL points at it."
    : "The precomputed data files could not be read. Check your connection and retry; locally, re-run scripts/export_dashboard.py.";
}

/** Error panel with the technical message, a hint and an optional Retry button. */
export function ErrorState({ what = "data", message, hint, onRetry }: {
  what?: string;
  message: string;
  hint?: string;
  onRetry?: () => void;
}) {
  return (
    <div role="alert" className="rounded-lg border border-ink-500/60 bg-ink-900/90 p-5">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-ink-100/50 font-mono text-[11px] text-ink-100" aria-hidden>
          !
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-ink-100">Couldn't load {what}</h2>
          <p className="mt-1 text-sm text-ink-300">{hint ?? errorHint()}</p>
          <p className="mt-2 break-words rounded bg-ink-950/70 px-2 py-1.5 font-mono text-[11px] text-ink-500">{message}</p>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="mt-3 rounded border border-accent/50 bg-accent/10 px-3 py-1 font-mono text-xs text-accent hover:bg-accent/20"
            >
              Retry
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

/** Nothing to show (not an error): a dashed panel with a short explanation. */
export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-ink-700 bg-ink-950/60 p-6 text-sm">
      <p className="font-medium text-ink-100">{title}</p>
      {children && <div className="mt-1 text-ink-300">{children}</div>}
    </div>
  );
}

/** One-line neutral notice, e.g. for a link that names something that doesn't exist. */
export function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="mb-4 rounded-md border border-ink-700 bg-ink-850 px-3 py-2 text-xs text-ink-300">{children}</div>
  );
}

/** Renders loading / error (with Retry), or the children once the data is ready. */
export function Loaded<T>({ state, what, tall, children }: {
  state: AsyncState<T> & { retry?: () => void };
  what?: string;
  tall?: boolean;
  children: (data: T) => ReactNode;
}) {
  if (state.status === "loading") return <LoadingState what={what} tall={tall} />;
  if (state.status === "error") return <ErrorState what={what} message={state.error} onRetry={state.retry} />;
  return <>{children(state.data)}</>;
}
