// Small pieces used on more than one page.
import { type ReactNode, useEffect, useState } from "react";
import { api, type Stats } from "./api.ts";
import { ago } from "./format.ts";

/** Set the browser tab's title. */
export function useTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · appa` : "appa · new grad and entry-level jobs in the U.S.";
  }, [title]);
}

/** A toggle chip: a button that says whether it is on. */
export function Chip({ on, onClick, children, count, label }: {
  on: boolean;
  onClick: () => void;
  children: ReactNode;
  count?: string;
  label?: string;
}) {
  return (
    <button type="button" className="chip" aria-pressed={on} onClick={onClick} aria-label={label}>
      {children}
      {/* The space keeps screen readers from saying "New grad1,204". */}
      {count && <> <span className="count">{count}</span></>}
    </button>
  );
}

/** The reposted, closed and close-match marks after a title. */
export function Badges({ reposted, closed, closeMatch }: { reposted: boolean; closed: boolean; closeMatch?: boolean }) {
  return (
    <>
      {reposted && <span className="badge" title="The company closed a job with this title and place in the last 30 days and posted it again">Reposted</span>}
      {closed && <span className="badge" title="No longer on the employer's board">Closed</span>}
      {closeMatch && <span className="badge" title="The title is close to your search, not an exact match">Close match</span>}
    </>
  );
}

/** How big and fresh the board is, from /api/stats ("47,067 U.S. jobs · 552 new today · updated 2 min ago"). */
export function Freshness() {
  const [stats, setStats] = useState<Stats | null>(null);
  useEffect(() => {
    const stop = new AbortController();
    api.stats(stop.signal).then(setStats, () => {});
    return () => stop.abort();
  }, []);
  if (!stats) return null;
  const read = stats.last_read_at ? ` · updated ${ago(stats.last_read_at)}` : "";
  return <>{`${stats.jobs_live.toLocaleString("en-US")} U.S. jobs · ${stats.new_today.toLocaleString("en-US")} new today${read}`}</>;
}

const LINES = { arrow: "M2 4l4 4 4-4", cross: "M2 2l8 8M10 2l-8 8", minus: "M2 6h8", plus: "M2 6h8M6 2v8" };

/** A small line drawing on a button, in the button's own color. */
export function Icon({ name }: { name: keyof typeof LINES }) {
  return <svg className={`icon ${name}`} viewBox="0 0 12 12" aria-hidden="true"><path d={LINES[name]} /></svg>;
}
