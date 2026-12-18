// Left navigation. On small screens it slides in over the page.

import { PAGES, type PageId } from "../pages";

const ICONS: Record<PageId, string> = {
  // simple stroke icons (24x24 paths)
  live: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 4a6 6 0 1 0 0 12 6 6 0 0 0 0-12zm0 6 6-5",
  lab: "M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3",
  alerts: "M12 3 2 20h20L12 3zm0 6v5m0 3v.01",
  results: "M4 20V10m6 10V4m6 16v-7m4 7H2",
  about: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 9v6m0-10v.01",
};

export function Sidebar({ page, open, onClose }: { page: PageId; open: boolean; onClose: () => void }) {
  return (
    <>
      {/* dim the page behind the drawer on mobile */}
      {open && <div className="fixed inset-0 z-20 bg-black/50 md:hidden" onClick={onClose} />}
      <nav
        className={`fixed inset-y-0 left-0 z-30 flex w-56 flex-col border-r border-ink-700 bg-ink-900 pt-12 transition-transform md:static md:z-auto md:translate-x-0 md:pt-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="px-4 pb-2 pt-4 font-mono text-[10px] uppercase tracking-[0.2em] text-ink-500">Console</div>
        <ul className="flex flex-col gap-0.5 px-2">
          {PAGES.map((p) => {
            const active = p.id === page;
            return (
              <li key={p.id}>
                <a
                  href={`#/${p.id}`}
                  onClick={onClose}
                  aria-current={active ? "page" : undefined}
                  className={`group flex items-center gap-3 rounded-md border-l-2 px-3 py-2 text-sm ${
                    active
                      ? "border-accent bg-accent/10 text-ink-100"
                      : "border-transparent text-ink-300 hover:bg-ink-850 hover:text-ink-100"
                  }`}
                >
                  <svg
                    width="16"
                    height="16"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    className={active ? "text-accent" : "text-ink-500 group-hover:text-ink-300"}
                  >
                    <path d={ICONS[p.id]} />
                  </svg>
                  <span className="flex flex-col leading-tight">
                    <span>{p.title}</span>
                    <span className="text-[11px] text-ink-500">{p.hint}</span>
                  </span>
                </a>
              </li>
            );
          })}
        </ul>

        <div className="mt-auto border-t border-ink-700 p-4 text-[11px] leading-relaxed text-ink-500">
          Advisory only: labels position reports, controls nothing. Not affiliated with any aviation authority.
        </div>
      </nav>
    </>
  );
}
