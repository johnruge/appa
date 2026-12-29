// Small pieces used on more than one page.
import { type ReactNode, useEffect, useState } from "react";
import { api, type Stats } from "./api.ts";
import { ago } from "./format.ts";

/** Set the browser tab's title. */
export function useTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · appa` : "appa · jobs for people starting out";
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

/** A quote from a posting. React escapes it, so nothing in a posting can run. */
export function Quote({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const long = text.length > 260 || text.split("\n").length > 4;
  return (
    <>
      <blockquote className={long && !open ? "short" : undefined}>{text}</blockquote>
      {long && (
        <button type="button" className="small" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Show less" : "Show all"}
        </button>
      )}
    </>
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

/** How big and fresh the board is, from /api/stats ("47,067 open jobs · 552 new today · updated 2 min ago"). */
export function Freshness({ after = "" }: { after?: string }) {
  const [stats, setStats] = useState<Stats | null>(null);
  useEffect(() => {
    const stop = new AbortController();
    api.stats(stop.signal).then(setStats, () => {});
    return () => stop.abort();
  }, []);
  if (!stats) return null;
  const read = stats.last_read_at ? ` · updated ${ago(stats.last_read_at)}` : "";
  return <>{`${stats.jobs_live.toLocaleString("en-US")} open jobs · ${stats.new_today.toLocaleString("en-US")} new today${read}${after}`}</>;
}
