// Small shared building blocks: panels, stat tiles, label legend, load states.
import type { ReactNode } from "react";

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

/** One-line legend (coloured dot + text per label), for map headers. */
export function InlineLegend() {
  const order: Label[] = ["trusted", "trusted_consistent", "unknown", "suspicious"];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]">
      {order.map((l) => (
        <span key={l} className="flex items-center gap-1.5" style={{ color: LABEL_HEX[l] }}>
          <span className="h-1.5 w-1.5 rounded-full" style={{ background: LABEL_HEX[l] }} />
          {LABEL_TEXT[l]}
        </span>
      ))}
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

/** Placeholder for features that arrive in a later build step. */
export function ComingNext({ step, children }: { step: number; children: ReactNode }) {
  return (
    <div className="flex items-start gap-3 rounded-md border border-dashed border-ink-700 bg-ink-950/60 p-4 text-sm text-ink-300">
      <span className="rounded bg-ink-850 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-accent">
        Step {step}
      </span>
      <div>{children}</div>
    </div>
  );
}

/** Renders loading / error, or the children once the data is ready. */
export function Loaded<T>({ state, children }: { state: AsyncState<T>; children: (data: T) => ReactNode }) {
  if (state.status === "loading") {
    return <div className="animate-pulse font-mono text-xs text-ink-500">Loading…</div>;
  }
  if (state.status === "error") {
    return (
      <div className="rounded-md border border-suspicious/40 bg-suspicious/10 p-3 font-mono text-xs text-suspicious">
        {state.error}
      </div>
    );
  }
  return <>{children(state.data)}</>;
}
