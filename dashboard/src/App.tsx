// App shell: top bar, sidebar, and the active page (chosen from the URL hash).

import { useEffect, useState, type JSX } from "react";
import { TopBar } from "./components/TopBar";
import { Sidebar } from "./components/Sidebar";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { pageFromHash, type PageId } from "./pages";
import { LiveMap } from "./pages/LiveMap";
import { AttackLab } from "./pages/AttackLab";
import { Alerts } from "./pages/Alerts";
import { Results } from "./pages/Results";
import { About } from "./pages/About";

const VIEWS: Record<PageId, () => JSX.Element> = {
  live: LiveMap,
  lab: AttackLab,
  alerts: Alerts,
  results: Results,
  about: About,
};

export default function App() {
  const [page, setPage] = useState<PageId>(() => pageFromHash(window.location.hash));
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const onHash = () => setPage(pageFromHash(window.location.hash));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const View = VIEWS[page];
  return (
    <div className="flex h-full flex-col overflow-hidden">
      <TopBar onMenu={() => setMenuOpen(true)} />
      <div className="flex min-h-0 flex-1">
        <Sidebar page={page} open={menuOpen} onClose={() => setMenuOpen(false)} />
        <main className="grid-bg min-w-0 flex-1 overflow-y-auto p-4 md:p-6">
          {/* key: moving to another page clears a crash on the previous one */}
          <ErrorBoundary key={page}>
            <View />
          </ErrorBoundary>
        </main>
      </div>
    </div>
  );
}
