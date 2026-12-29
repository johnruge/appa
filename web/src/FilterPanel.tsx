// The filters: one bar that shows only the filters in use, and rows of toggle chips that fold away.
import { type FormEvent, type ReactNode, useState } from "react";
import type { Facets, Level } from "./api.ts";
import {
  changed, DEFAULT_WINDOW, DEFAULTS, FAMILIES, type Filters, isDay, isMonth, isRange, JOB_TYPES, LEVELS, openToAll, SPONSORSHIP,
  toggle, WORKPLACE,
} from "./filters.ts";
import {
  familyName, formatCount, formatDay, jobTypeName, LEVEL_NAMES, sponsorshipName, todayInNewYork, workplaceName,
} from "./format.ts";
import { Chip } from "./parts.tsx";
import { PlaceBox } from "./PlaceBox.tsx";
import { countryName, type Place, placeName } from "./places.ts";

type Props = {
  filters: Filters;
  facets: Facets | null;
  places?: Place[]; // for the location box's suggestions
  set: (next: Filters) => void;
  startOpen?: boolean;
};

const WINDOW_CHOICES = [
  { value: "1d", label: "24 hours" },
  { value: "3d", label: "3 days" },
  { value: "week", label: "This week" },
  { value: "month", label: "This month" },
  { value: "90d", label: "3 months" },
  { value: "all", label: "Any time" },
];
const OPEN_KEY = "appa.filters.open"; // whether the person left the filter rows open

/** Whether the filter rows are open: open unless the person hid them last time. */
function wasOpen(): boolean {
  try {
    return localStorage.getItem(OPEN_KEY) !== "0";
  } catch {
    return true; // storage can be blocked; open is the default
  }
}

/** The window in words: "last 3 months", "in November 2026", "on Dec 20, 2026". */
export function windowName(window: string): string {
  if (isMonth(window)) return `in ${monthName(window)}`;
  if (isDay(window)) return `on ${formatDay(window)}`;
  if (isRange(window)) {
    const [a, b] = window.split("..");
    return `from ${formatDay(a ?? "")} to ${formatDay(b ?? "")}`;
  }
  if (window === "week") return "this week";
  if (window === "month") return "this month";
  if (window === "all") return "any time";
  const days: Record<string, string> = { "1d": "24 hours", "3d": "3 days", "7d": "7 days", "30d": "30 days", "90d": "3 months" };
  return days[window] ? `in the last ${days[window]}` : "";
}

type InUse = { label: string; without: Filters };

/** The filters in use, each with what the filters become when it is taken off. */
export function inUse(f: Filters): InUse[] {
  const out: InUse[] = [];
  const add = (label: string, without: Partial<Filters>) => out.push({ label, without: { ...f, ...without } });
  for (const l of f.levels) add(LEVEL_NAMES[l], { levels: f.levels.filter((x) => x !== l) });
  if (f.window !== "all") add(`Dropped ${windowName(f.window)}`, { window: "all" });
  for (const v of f.sponsorship) add(`Visa: ${sponsorshipName(v).toLowerCase()}`, { sponsorship: f.sponsorship.filter((x) => x !== v) });
  if (openToAll(f)) {
    add("Open to all", { citizenship: "", clearance: "" });
  } else {
    if (f.citizenship === "required") add("U.S. citizenship required", { citizenship: "" });
    if (f.citizenship === "not_mentioned") add("No citizenship rule", { citizenship: "" });
    if (f.clearance === "required") add("Clearance required", { clearance: "" });
    if (f.clearance === "not_mentioned") add("No clearance rule", { clearance: "" });
  }
  for (const v of f.workplace) add(workplaceName(v), { workplace: f.workplace.filter((x) => x !== v) });
  for (const v of f.jobType) add(jobTypeName(v), { jobType: f.jobType.filter((x) => x !== v) });
  for (const v of f.family) add(familyName(v), { family: f.family.filter((x) => x !== v) });
  if (f.salaryMin !== null) add(`At least $${f.salaryMin.toLocaleString("en-US")} a year`, { salaryMin: null });
  if (f.deadlineWithin !== null) add(`Closes within ${f.deadlineWithin} days`, { deadlineWithin: null });
  if (f.hideReposts) add("No reposts", { hideReposts: false });
  for (const p of f.place) add(placeName(p), { place: f.place.filter((x) => x !== p) });
  if (f.region) add(placeName(`US-${f.region}`), { region: "", country: "" });
  else if (f.country) add(countryName(f.country), { country: "" });
  return out;
}

/** The filter bar and, when open, the filter rows under it. */
export function FilterPanel({ filters: f, facets, places = [], set, startOpen }: Props) {
  const count = (facet: keyof Facets, value: string) => formatCount(facets?.[facet]?.[value]);
  const [open, setOpen] = useState(() => startOpen ?? wasOpen());
  // Read once: if open followed the picks, taking off the last field would fold the list mid-click.
  const [familyOpen] = useState(() => f.family.length > 0);
  const used = inUse(f);

  function flip() {
    setOpen(!open);
    try {
      localStorage.setItem(OPEN_KEY, open ? "0" : "1");
    } catch {
      // storage can be blocked; the choice just isn't kept
    }
  }

  return (
    <section className="filter-box" aria-label="Filters">
      <div className="filter-bar">
        <button type="button" className="toggle" aria-expanded={open} aria-controls="filter-rows" onClick={flip}>
          {open ? "Hide filters" : "Show filters"}
        </button>
        {!open && (
          <ul className="in-use" aria-label="Filters in use">
            {used.length === 0 && <li className="small">every job</li>}
            {used.map((u) => (
              <li key={u.label}>
                <Chip on onClick={() => set(u.without)} label={`Remove the filter: ${u.label}`}>{`${u.label} ×`}</Chip>
              </li>
            ))}
          </ul>
        )}
        {changed(f) && (
          <button type="button" className="reset" onClick={() => set({ ...DEFAULTS, q: f.q, levelWords: f.levelWords })}>
            Reset
          </button>
        )}
      </div>
      {open && <dl id="filter-rows" className="filters">
        <Row label="Level">
          {LEVELS.map((level: Level) => (
            <Chip key={level} on={f.levels.includes(level)} count={count("level", level)}
              onClick={() => set({ ...f, levels: toggle(f.levels, level) })}>
              {LEVEL_NAMES[level]}
            </Chip>
          ))}
          {f.levels.length === 0 && <span className="small">every level</span>}
        </Row>

        <Row label="Dropped">
          {WINDOW_CHOICES.map((w) => (
            <Chip key={w.label} on={f.window === w.value} onClick={() => set({ ...f, window: w.value })}>{w.label}</Chip>
          ))}
          <MonthBox window={f.window} onChange={(window) => set({ ...f, window })} />
          <RangeBox window={f.window} onChange={(window) => set({ ...f, window })} />
        </Row>

        <Row label="Visa">
          {SPONSORSHIP.map((v) => (
            <Chip key={v} on={f.sponsorship.includes(v)} count={count("sponsorship", v)}
              onClick={() => set({ ...f, sponsorship: toggle(f.sponsorship, v) })}>
              {sponsorshipName(v)}
            </Chip>
          ))}
        </Row>

        <Row label="Citizenship">
          <Chip on={openToAll(f)} label="Open to all: no U.S. citizenship or clearance asked for"
            onClick={() => set({ ...f, ...(openToAll(f) ? { citizenship: "", clearance: "" } : { citizenship: "not_mentioned", clearance: "not_mentioned" }) })}>
            Open to all
          </Chip>
          <Chip on={f.citizenship === "required"}
            onClick={() => set({ ...f, citizenship: f.citizenship === "required" ? "" : "required", clearance: f.clearance === "not_mentioned" ? "" : f.clearance })}>
            U.S. citizenship required
          </Chip>
          <Chip on={f.clearance === "required"}
            onClick={() => set({ ...f, clearance: f.clearance === "required" ? "" : "required", citizenship: f.citizenship === "not_mentioned" ? "" : f.citizenship })}>
            Clearance required
          </Chip>
        </Row>

        <Row label="Workplace">
          {WORKPLACE.map((v) => (
            <Chip key={v} on={f.workplace.includes(v)} count={count("workplace", v)}
              onClick={() => set({ ...f, workplace: toggle(f.workplace, v) })}>
              {workplaceName(v)}
            </Chip>
          ))}
        </Row>

        <Row label="Location">
          {f.place.map((p) => (
            <Chip key={p} on onClick={() => set({ ...f, place: f.place.filter((x) => x !== p) })}
              label={`Remove the location ${placeName(p)}`}>
              {`${placeName(p)} ×`}
            </Chip>
          ))}
          {(f.region || f.country) && (
            <Chip on onClick={() => set({ ...f, country: "", region: "" })}>
              {`${f.region ? placeName(`US-${f.region}`) : countryName(f.country)} ×`}
            </Chip>
          )}
          <PlaceBox places={places} chosen={f.place} onAdd={(p) => set({ ...f, place: [...f.place, p] })} />
        </Row>

        <Row label="Job type">
          {JOB_TYPES.map((v) => (
            <Chip key={v} on={f.jobType.includes(v)} count={count("job_type", v)}
              onClick={() => set({ ...f, jobType: toggle(f.jobType, v) })}>
              {jobTypeName(v)}
            </Chip>
          ))}
        </Row>

        <Row label="Field">
          <details open={familyOpen || undefined}>
            <summary className="small">
              {f.family.length ? f.family.map(familyName).join(", ") : "Any field"}
            </summary>
            <div className="options">
              {FAMILIES.map((v) => (
                <Chip key={v} on={f.family.includes(v)} count={count("family", v)}
                  onClick={() => set({ ...f, family: toggle(f.family, v) })}>
                  {familyName(v)}
                </Chip>
              ))}
            </div>
          </details>
        </Row>

        <Row label="Salary">
          <NumberBox label="Yearly salary at least" before="at least $" after="a year" step={5000} max={10_000_000}
            value={f.salaryMin} onChange={(n) => set({ ...f, salaryMin: n })} />
        </Row>

      </dl>}
    </section>
  );
}

/** One labelled filter row. */
function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd className="options">{children}</dd>
    </div>
  );
}

/** The "in one month" picker; choosing a month applies it, clearing it goes back to the default. */
function MonthBox({ window, onChange }: { window: string; onChange: (window: string) => void }) {
  const month = isMonth(window) ? window : "";
  return (
    <label>
      <span className="unseen">In one month (New York time)</span>
      <select className="month" value={month} onChange={(e) => onChange(e.target.value || DEFAULT_WINDOW)}>
        <option value="">A month…</option>
        {lastMonths(todayInNewYork().slice(0, 7), 12).map((m) => (
          <option key={m} value={m}>{monthName(m)}</option>
        ))}
      </select>
    </label>
  );
}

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

/** The days a window names, as the range boxes show them ("" when it names none). */
function rangeOf(window: string): [string, string] {
  if (isDay(window)) return [window, window];
  if (isRange(window)) return window.split("..") as [string, string];
  return ["", ""];
}

/** What the range boxes' text does to the window: the new window, or null to leave it as it is. A start
 * with no end runs to today; a half-typed date waits; both boxes emptied on leaving clear the range. */
export function rangeChange(from: string, to: string, window: string, leaving: boolean, today: string): string | null {
  if (isDay(from) && (isDay(to) || (to === "" && leaving))) {
    const end = to || today;
    if (end < from) return null;
    const next = from === end ? from : `${from}..${end}`;
    return next === window ? null : next;
  }
  if (leaving && from === "" && to === "" && (isDay(window) || isRange(window))) return DEFAULT_WINDOW;
  return null;
}

/** Two date boxes for a range of days ("from", "to"); one day is the same date in both. */
function RangeBox({ window, onChange }: { window: string; onChange: (window: string) => void }) {
  const [from0, to0] = rangeOf(window);
  const [from, setFrom] = useState(from0);
  const [to, setTo] = useState(to0);
  const [shown, setShown] = useState(window);
  // The address can change the range (Back, a chip, Reset), and the boxes must follow.
  if (window !== shown) {
    setShown(window);
    setFrom(from0);
    setTo(to0);
  }
  const today = todayInNewYork();

  function change(nextFrom: string, nextTo: string, leaving: boolean) {
    setFrom(nextFrom);
    setTo(nextTo);
    const next = rangeChange(nextFrom, nextTo, window, leaving, today);
    if (next !== null) onChange(next);
  }

  return (
    <span className="range">
      <label>
        <span aria-hidden="true">from</span>
        <span className="unseen">Dropped from (New York time)</span>
        <input className="day" type="date" min="2000-01-01" max={today} value={from}
          onChange={(e) => change(e.target.value, to, false)} onBlur={(e) => change(e.target.value, to, true)} />
      </label>
      <label>
        <span aria-hidden="true">to</span>
        <span className="unseen">Dropped until (New York time)</span>
        <input className="day" type="date" min={from || "2000-01-01"} max={today} value={to}
          onChange={(e) => change(from, e.target.value, false)} onBlur={(e) => change(from, e.target.value, true)} />
      </label>
    </span>
  );
}

type NumberProps = {
  label: string;
  before: string;
  after: string;
  step: number;
  max: number;
  value: number | null;
  onChange: (n: number | null) => void;
};

/** A small number box that applies its value on Enter or when it loses focus. */
function NumberBox({ label, before, after, step, max, value, onChange }: NumberProps) {
  const [text, setText] = useState(value === null ? "" : String(value));
  const [shown, setShown] = useState(value);
  // The address can change the value (Back, Reset), and the box must follow.
  if (value !== shown) {
    setShown(value);
    setText(value === null ? "" : String(value));
  }

  function apply(e?: FormEvent) {
    e?.preventDefault();
    const t = text.trim();
    const n = /^\d{1,8}$/.test(t) ? Math.min(Number(t), max) : null;
    setText(n === null ? "" : String(n));
    if (n !== value) onChange(n);
  }

  return (
    <label>
      <span aria-hidden="true">{before}</span>
      <input className="num" type="number" inputMode="numeric" min={0} max={max} step={step} value={text}
        aria-label={label}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => apply()}
        onKeyDown={(e) => { if (e.key === "Enter") apply(e); }} />
      <span aria-hidden="true">{after}</span>
    </label>
  );
}
