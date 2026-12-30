// The filters, laid out the way people know from LinkedIn: a row of buttons under the search, each opening a short list,
// and "All filters" with everything in one panel. A button that is on is filled and says what it is set to.
import { type FocusEvent, type ReactNode, useEffect, useId, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import type { Facets } from "./api.ts";
import {
  changed, DEFAULT_WINDOW, DEFAULTS, FAMILIES, type Filters, isDay, isMonth, isRange, JOB_TYPES, LEVELS, openToAll, SPONSORSHIP,
  toggle, WORKPLACE,
} from "./filters.ts";
import {
  familyName, formatCount, formatDay, jobsCount, jobTypeName, LEVEL_NAMES, sponsorshipName, todayInNewYork, workplaceName,
} from "./format.ts";
import { Chip } from "./parts.tsx";
import { PlaceBox } from "./PlaceBox.tsx";
import { countryName, MAX_PLACES, type Place, placeName, suggest } from "./places.ts";

export type Kind = "level" | "field" | "place" | "window" | "visa" | "workplace" | "type" | "pay" | "citizenship";

const LABELS: Record<Kind, string> = {
  level: "Level", field: "Field", place: "Location", window: "Dropped", visa: "Visa", workplace: "Workplace", type: "Job type",
  pay: "Pay", citizenship: "Citizenship",
};
const KINDS = Object.keys(LABELS) as Kind[];
const IN_ROW = 6; // the first six always have a button; the others get one while they are on

const WINDOW_NAMES: Record<string, string> = {
  "1d": "Last 24 hours", "3d": "Last 3 days", week: "This week", month: "This month", "90d": "Last 3 months", all: "Any time",
};
const OLDER_WINDOWS: Record<string, string> = { "7d": "Last 7 days", "30d": "Last 30 days" }; // only addresses have these
const SALARIES = [40_000, 60_000, 80_000, 100_000, 120_000, 150_000];
const SHORT_VISA: Record<string, string> = { unknown: "Visa not stated", yes: "Sponsors visas", no: "Doesn't sponsor visas" };

/** A window in words: "Last 3 months", "November 2026", "Dec 20, 2026". */
export function windowName(window: string): string {
  if (isMonth(window)) return monthName(window);
  if (isDay(window)) return formatDay(window);
  if (isRange(window)) return window.split("..").map(formatDay).join(" to ");
  return WINDOW_NAMES[window] ?? OLDER_WINDOWS[window] ?? window;
}

const salaryName = (n: number) => `$${n.toLocaleString("en-US")}+`;

/** What one kind of filter is set to, in words; empty when it lets everything through. */
function picked(f: Filters, kind: Kind): string[] {
  switch (kind) {
    case "level": return f.levels.map((l) => LEVEL_NAMES[l]);
    case "field": return f.family.map(familyName);
    case "place": return [...f.place.map(placeName), ...(f.region ? [placeName(`US-${f.region}`)] : f.country ? [countryName(f.country)] : [])];
    case "window": return f.window === "all" ? [] : [windowName(f.window)];
    case "visa": return f.sponsorship.map((v) => SHORT_VISA[v] ?? sponsorshipName(v));
    case "workplace": return f.workplace.map((v) => (v === "unknown" ? "Workplace not stated" : workplaceName(v)));
    case "type": return f.jobType.map((v) => (v === "unknown" ? "Job type not stated" : jobTypeName(v)));
    case "pay": return f.salaryMin === null ? [] : [salaryName(f.salaryMin)];
    case "citizenship": return openToAll(f) ? ["Open to all"] : [
      f.citizenship === "required" ? "Citizenship required" : f.citizenship === "not_mentioned" ? "No citizenship rule" : "",
      f.clearance === "required" ? "Clearance required" : f.clearance === "not_mentioned" ? "No clearance rule" : "",
    ].filter(Boolean);
  }
}

/** The words on a filter's button: its name, or what it is set to when that is short ("New grad, Entry"), or how many. */
export function buttonWords(f: Filters, kind: Kind): { words: string; on: boolean } {
  const values = picked(f, kind);
  const all = values.join(", ");
  if (values.length === 0) return { words: LABELS[kind], on: false };
  const short = values.length === 1 || (values.length === 2 && all.length <= 24 && !values.some((v) => v.includes(",")));
  return { words: short ? all : `${LABELS[kind]} · ${values.length}`, on: true };
}

/** The view with one kind of filter back at its default. */
export function cleared(f: Filters, kind: Kind): Filters {
  const { levels, window, family, place, country, region, sponsorship, workplace, jobType, salaryMin, citizenship, clearance } = DEFAULTS;
  const parts: Record<Kind, Partial<Filters>> = {
    level: { levels }, window: { window }, field: { family }, place: { place, country, region }, visa: { sponsorship },
    workplace: { workplace }, type: { jobType }, pay: { salaryMin }, citizenship: { citizenship, clearance },
  };
  return { ...f, ...parts[kind] };
}

const NARROW = "(max-width: 40rem)"; // the phone layout in styles.css

/** Whether the screen is a phone's, where a list opens as a sheet from the bottom instead of under its button. */
function useNarrow(): boolean {
  return useSyncExternalStore(
    (changed) => {
      const media = matchMedia(NARROW);
      media.addEventListener("change", changed);
      return () => media.removeEventListener("change", changed);
    },
    () => matchMedia(NARROW).matches,
    () => false,
  );
}

type Props = {
  filters: Filters;
  facets: Facets | null;
  places?: Place[]; // for the location box and its usual places
  total?: number | null; // how many jobs match now; null while that is loading
  set: (next: Filters) => void;
  start?: Kind; // the list that is open at first; none unless a test asks
};

/** The row of filter buttons, and whichever list or panel is open. */
export function FilterBar({ filters: f, facets, places = [], total = null, set, start }: Props) {
  const [open, setOpen] = useState<Kind | "all" | null>(start ?? null);
  const narrow = useNarrow();
  const row = KINDS.filter((kind, i) => i < IN_ROW || buttonWords(f, kind).on);
  const close = () => setOpen(null);
  const choices = (kind: Kind) => <Choices kind={kind} f={f} facets={facets} places={places} set={set} />;
  const everything = { ...DEFAULTS, q: f.q, levelWords: f.levelWords };

  return (
    <section className="filters" aria-label="Filters">
      <div className="pills">
        {row.map((kind) => {
          const { words, on } = buttonWords(f, kind);
          const list = open === kind && !narrow;
          return (
            <Opener key={kind} label={LABELS[kind]} open={list} onClose={close} button={
              <button type="button" className="pill" data-on={on || undefined} aria-haspopup="dialog" aria-expanded={open === kind}
                aria-label={on ? `${LABELS[kind]}: ${words}` : undefined} onClick={() => setOpen(open === kind ? null : kind)}>
                {words}<Arrow />
              </button>
            }>
              <div className="body" data-kind={kind}>{choices(kind)}</div>
              <Foot total={total} reset={() => set(cleared(f, kind))} done={close} label={LABELS[kind]} />
            </Opener>
          );
        })}
        <button type="button" className="pill all" aria-haspopup="dialog" onClick={() => setOpen("all")}>All filters</button>
        {/* Only an address can ask for these two, so all there is to do is take them off. */}
        {f.deadlineWithin !== null && <Chip on onClick={() => set({ ...f, deadlineWithin: null })}>{`Closes within ${f.deadlineWithin} days ×`}</Chip>}
        {f.hideReposts && <Chip on onClick={() => set({ ...f, hideReposts: false })}>No reposts ×</Chip>}
        {changed(f) && <button type="button" className="quiet" onClick={() => set(everything)}>Reset</button>}
      </div>
      {open !== null && (open === "all" || narrow) && (
        <Sheet title={open === "all" ? "All filters" : LABELS[open]} full={open === "all"} onClose={close}
          foot={(done) => <Foot total={total} reset={() => set(open === "all" ? everything : cleared(f, open))} done={done} />}>
          {open === "all"
            ? KINDS.map((kind) => <fieldset key={kind} data-kind={kind}><legend>{LABELS[kind]}</legend>{choices(kind)}</fieldset>)
            : <div data-kind={open}>{choices(open)}</div>}
        </Sheet>
      )}
    </section>
  );
}

/** A button with a list under it. The list closes on Escape, on a click elsewhere, and when the focus moves on. */
function Opener({ label, button, open, onClose, children }: { label: string; button: ReactNode; open: boolean; onClose: () => void; children: ReactNode }) {
  const box = useRef<HTMLSpanElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;

  // A list near the right edge moves left until it fits, and is never taller than the window below its button.
  useLayoutEffect(() => {
    const el = list.current;
    if (!open || !el) return;
    const fit = () => {
      el.style.left = "";
      const { right, top } = el.getBoundingClientRect();
      const over = right - (document.documentElement.clientWidth - 16);
      el.style.left = over > 0 ? `${-over}px` : "";
      el.style.maxHeight = `${Math.max(240, window.innerHeight - top - 16)}px`;
    };
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      close.current();
      box.current?.querySelector("button")?.focus();
    };
    const press = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) close.current();
    };
    document.addEventListener("keydown", key);
    document.addEventListener("pointerdown", press);
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("pointerdown", press);
    };
  }, [open]);

  function left(e: FocusEvent) {
    if (open && e.relatedTarget && !box.current?.contains(e.relatedTarget)) onClose();
  }
  return (
    <span ref={box} className="opener" onBlur={left}>
      {button}
      {open && <div ref={list} className="popover" role="dialog" aria-label={label}>{children}</div>}
    </span>
  );
}

/** A panel over the page: all the filters from the right, or on a phone one list from the bottom. */
function Sheet({ title, full, onClose, foot, children }: {
  title: string; full: boolean; onClose: () => void; foot: (done: () => void) => ReactNode; children: ReactNode;
}) {
  const box = useRef<HTMLDialogElement>(null);
  const done = () => box.current?.close(); // the browser gives the focus back to the button that opened it
  useEffect(() => {
    if (box.current && !box.current.open) box.current.showModal();
  }, []);
  return (
    <dialog ref={box} className={full ? "sheet" : "sheet low"} aria-label={title} onClose={onClose}
      onClick={(e) => { if (e.target === e.currentTarget) done(); /* the dimmed page around it */ }}>
      <div className="inside">
        <header><h2>{title}</h2><button type="button" className="shut" aria-label="Close" onClick={done}>×</button></header>
        <div className="body">{children}</div>
        {foot(done)}
      </div>
    </dialog>
  );
}

/** The end of a list: put it back as it was, or go and see the jobs. Choices apply at once, so this only closes. */
function Foot({ total, reset, done, label }: { total: number | null; reset: () => void; done: () => void; label?: string }) {
  return (
    <div className="foot">
      <button type="button" className="quiet" aria-label={label && `Reset ${label.toLowerCase()}`} onClick={reset}>Reset</button>
      <button type="button" className="pill" data-on onClick={done}>
        {total === null ? "Show jobs" : total === 0 ? "No jobs match" : `Show ${jobsCount(total)}`}
      </button>
    </div>
  );
}

/** The small arrow on a button that opens a list; it turns over while the list is open. */
const Arrow = () => (
  <svg className="arrow" viewBox="0 0 10 6" aria-hidden="true"><path d="M1 1l4 4 4-4" /></svg>
);

type OptionProps = { on: boolean; name: string; count?: string; group?: string; off?: boolean; onChange: () => void };

/** One choice: a checkbox, or a radio button when only one of its group can be on. */
function Option({ on, name, count, group, off, onChange }: OptionProps) {
  return (
    <label className="option">
      <input type={group ? "radio" : "checkbox"} name={group} checked={on} disabled={off} onChange={onChange} />
      <span>{name}</span>
      {count && <span className="count">{count}</span>}
    </label>
  );
}

type ChoicesProps = { kind: Kind; f: Filters; facets: Facets | null; places: Place[]; set: (next: Filters) => void };

/** The choices of one kind of filter. */
function Choices({ kind, f, facets, places, set }: ChoicesProps) {
  const group = useId();
  /** A checkbox for each value of a filter that takes several. */
  const boxes = <T extends string>(values: readonly T[], on: T[], facet: keyof Facets, name: (v: T) => string, pick: (next: T[]) => Partial<Filters>) =>
    values.map((v) => (
      <Option key={v} on={on.includes(v)} name={name(v)} count={formatCount(facets?.[facet]?.[v])} onChange={() => set({ ...f, ...pick(toggle(on, v)) })} />
    ));
  switch (kind) {
    case "level":
      return boxes(LEVELS, f.levels, "level", (v) => LEVEL_NAMES[v], (levels) => ({ levels }));
    case "field":
      return boxes(FAMILIES, f.family, "family", familyName, (family) => ({ family }));
    case "visa":
      return boxes(SPONSORSHIP, f.sponsorship, "sponsorship", sponsorshipName, (sponsorship) => ({ sponsorship }));
    case "workplace":
      return boxes(WORKPLACE, f.workplace, "workplace", workplaceName, (workplace) => ({ workplace }));
    case "type":
      return boxes(JOB_TYPES, f.jobType, "job_type", jobTypeName, (jobType) => ({ jobType }));
    case "pay": {
      const amounts = f.salaryMin === null || SALARIES.includes(f.salaryMin) ? SALARIES : [f.salaryMin, ...SALARIES];
      return (
        <>
          <Option group={group} on={f.salaryMin === null} name="Any pay" onChange={() => set({ ...f, salaryMin: null })} />
          {amounts.map((n) => <Option key={n} group={group} on={f.salaryMin === n} name={`${salaryName(n)} a year`} onChange={() => set({ ...f, salaryMin: n })} />)}
        </>
      );
    }
    case "window": {
      const own = f.window in WINDOW_NAMES || recentMonths().includes(f.window) ? [] : [f.window]; // from an older address
      return (
        <>
          {[...own, ...Object.keys(WINDOW_NAMES)].map((w) => (
            <Option key={w} group={group} on={f.window === w} name={windowName(w)} onChange={() => set({ ...f, window: w })} />
          ))}
          <MonthBox window={f.window} onChange={(window) => set({ ...f, window })} />
        </>
      );
    }
    case "place": {
      const usual = suggest(places, "", [], 6).map((p) => p.place); // without counts: a place's is for the whole board, not this view
      return (
        <>
          <PlaceBox places={places} chosen={f.place} onAdd={(p) => set({ ...f, place: [...f.place, p] })} />
          {(f.region || f.country) && (
            <Option on name={f.region ? placeName(`US-${f.region}`) : countryName(f.country)} onChange={() => set({ ...f, country: "", region: "" })} />
          )}
          {[...f.place.filter((p) => !usual.includes(p)), ...usual].map((p) => (
            <Option key={p} on={f.place.includes(p)} name={placeName(p)} off={!f.place.includes(p) && f.place.length >= MAX_PLACES}
              onChange={() => set({ ...f, place: toggle(f.place, p) })} />
          ))}
        </>
      );
    }
    case "citizenship":
      return (
        <>
          <Option on={openToAll(f)} name="Open to all"
            onChange={() => set({ ...f, ...(openToAll(f) ? { citizenship: "", clearance: "" } : { citizenship: "not_mentioned", clearance: "not_mentioned" }) })} />
          <Option on={f.citizenship === "required"} name="U.S. citizenship required"
            onChange={() => set({ ...f, citizenship: f.citizenship === "required" ? "" : "required", clearance: f.clearance === "not_mentioned" ? "" : f.clearance })} />
          <Option on={f.clearance === "required"} name="Clearance required"
            onChange={() => set({ ...f, clearance: f.clearance === "required" ? "" : "required", citizenship: f.citizenship === "not_mentioned" ? "" : f.citizenship })} />
        </>
      );
  }
}

/** The "in one month" picker; choosing a month applies it, clearing it goes back to the default. */
function MonthBox({ window, onChange }: { window: string; onChange: (window: string) => void }) {
  const month = recentMonths().includes(window) ? window : "";
  return (
    <label className="option">
      <span className="unseen">In one month (New York time)</span>
      <select className="month" value={month} onChange={(e) => onChange(e.target.value || DEFAULT_WINDOW)}>
        <option value="">One month…</option>
        {recentMonths().map((m) => <option key={m} value={m}>{monthName(m)}</option>)}
      </select>
    </label>
  );
}

/** The months the picker offers: the last twelve, in New York time. */
const recentMonths = () => lastMonths(todayInNewYork().slice(0, 7), 12);

/** The n months up to and including this one ("2026-12"), newest first. */
export function lastMonths(thisMonth: string, n: number): string[] {
  const y = Number(thisMonth.slice(0, 4));
  const m = Number(thisMonth.slice(5, 7));
  return Array.from({ length: n }, (_, i) => new Date(Date.UTC(y, m - 1 - i, 1)).toISOString().slice(0, 7));
}

/** "2026-11" as "November 2026". */
function monthName(month: string): string {
  return new Date(`${month}-01T12:00:00Z`).toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
}
