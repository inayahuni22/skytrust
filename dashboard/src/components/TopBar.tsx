// Top bar: SkyTrust brand, the two standing disclaimers, and the active data source.

import type { ReactNode } from "react";
import { dataSource } from "../data";

function Tag({ children, tone }: { children: ReactNode; tone: "notice" | "info" | "muted" }) {
  const tones = {
    // Neutral, not amber: amber only means Unknown.
    notice: "border-ink-100/40 bg-ink-100/10 text-ink-100",
    info: "border-accent/40 bg-accent/10 text-accent",
    muted: "border-ink-700 bg-ink-850 text-ink-300",
  };
  return (
    <span className={`whitespace-nowrap rounded border px-1.5 py-0.5 font-mono text-[10px] uppercase sm:px-2 sm:text-[11px] sm:tracking-wider ${tones[tone]}`}>
      {children}
    </span>
  );
}

export function TopBar({ onMenu }: { onMenu: () => void }) {
  return (
    <header className="flex h-12 shrink-0 items-center gap-2 border-b border-ink-700 bg-ink-900/95 px-3 backdrop-blur md:px-4">
      <button
        type="button"
        onClick={onMenu}
        className="rounded p-1.5 text-ink-300 hover:bg-ink-850 hover:text-ink-100 md:hidden"
        aria-label="Open navigation"
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M4 6h16M4 12h16M4 18h16" />
        </svg>
      </button>

      <a href="#/live" className="flex items-center gap-2">
        <img src="/favicon.svg" alt="" className="h-6 w-6" />
        <span className="font-mono text-sm font-semibold tracking-[0.1em] text-ink-100 sm:tracking-[0.2em]">SKYTRUST</span>
      </a>
      <span className="hidden text-xs text-ink-500 lg:inline">Airspace position-report trust checks · Dubai</span>

      <div className="ml-auto flex items-center gap-1.5 sm:gap-2">
        <Tag tone="notice">Simulated data</Tag>
        <Tag tone="info">Advisory only</Tag>
        <span className="hidden sm:inline">
          <Tag tone="muted">
            Source: <span className="text-ink-100">{dataSource.label}</span>
          </Tag>
        </span>
      </div>
    </header>
  );
}
