// The filters as one sentence: "New grad and entry-level jobs in any field, anywhere, dropped in the last 3 months."
// Each underlined part opens its own choices under the sentence, one kind at a time, so nobody meets every filter at once.
// A part someone has set has an × that takes it off; the others have an arrow, which says there is something to open.
import { type FormEvent, type MouseEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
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

export type Kind = "level" | "field" | "place" | "window" | "visa" | "workplace" | "type" | "pay" | "citizenship";

const KINDS: { kind: Kind; label: string }[] = [
  { kind: "level", label: "Level" },
  { kind: "field", label: "Field" },
  { kind: "place", label: "Location" },
  { kind: "window", label: "Dropped" },
  { kind: "visa", label: "Visa" },
  { kind: "workplace", label: "Workplace" },
  { kind: "type", label: "Job type" },
  { kind: "pay", label: "Pay" },
  { kind: "citizenship", label: "Citizenship" },
];

// The fields with the most new-grad and entry jobs: these show first, and the rest are one tap away.
const FIRST_FIELDS: readonly string[] = [
  "software", "data_ml", "engineering", "sales", "marketing", "customer_support", "operations", "finance_accounting", "healthcare",
  "trades_manufacturing",
];

const WINDOW_CHOICES = [
  { value: "1d", label: "24 hours" },
  { value: "3d", label: "3 days" },
  { value: "week", label: "This week" },
  { value: "month", label: "This month" },
  { value: "90d", label: "3 months" },
  { value: "all", label: "Any time" },
];

/** The window in words: "in the last 3 months", "in November 2026", "on Dec 20, 2026". */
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

const LEVEL_WORDS: Record<Level, string> = {
  new_grad: "new grad", entry: "entry-level", intern: "intern", mid: "mid-level", senior: "senior", unconfirmed: "unconfirmed-level",
  mixed: "mixed-level", any: "any-level",
};

/** Words as a list in a sentence, cut after two: "a", "a and b", "a, b and 3 more". */
function listed(words: string[], and = "and"): string {
  if (words.length <= 2) return words.join(` ${and} `);
  return words.length === 3 ? `${words[0]}, ${words[1]} ${and} ${words[2]}` : `${words[0]}, ${words[1]} ${and} ${words.length - 2} more`;
}

export type Part = { kind: Kind; words: string; before: string };

/** The view as a sentence. The first four parts are always there; the others only when that filter is on. */
export function sentence(f: Filters): Part[] {
  const places = [...f.place.map(placeName), ...(f.region ? [placeName(`US-${f.region}`)] : f.country ? [countryName(f.country)] : [])];
  const out: Part[] = [
    { kind: "level", before: "", words: f.levels.length ? capital(listed(f.levels.map((l) => LEVEL_WORDS[l]))) : "All" },
    { kind: "field", before: " jobs in ", words: f.family.length ? listed(f.family.map((v) => familyName(v).toLowerCase())) : "any field" },
    places.length
      ? { kind: "place", before: ", in ", words: listed(places, "or") }
      : { kind: "place", before: ", ", words: "anywhere" },
    { kind: "window", before: ", dropped ", words: windowName(f.window) },
  ];
  const add = (kind: Kind, words: string) => words && out.push({ kind, before: ", ", words });
  add("visa", listed(f.sponsorship.map((v) => (v === "unknown" ? "visa not stated" : lower(sponsorshipName(v)))), "or"));
  add("workplace", listed(f.workplace.map((v) => (v === "unknown" ? "workplace not stated" : workplaceName(v).toLowerCase())), "or"));
  add("type", listed(f.jobType.map((v) => (v === "unknown" ? "job type not stated" : jobTypeName(v).toLowerCase())), "or"));
  add("pay", f.salaryMin === null ? "" : `$${f.salaryMin.toLocaleString("en-US")}+ a year`);
  add("citizenship", openToAll(f) ? "open to all citizenships" : listed([
    f.citizenship === "required" ? "U.S. citizenship required" : f.citizenship === "not_mentioned" ? "no citizenship rule" : "",
    f.clearance === "required" ? "clearance required" : f.clearance === "not_mentioned" ? "no clearance rule" : "",
  ].filter(Boolean)));
  return out;
}

/** The view without one kind of filter. Level and Dropped always say something, so they are changed, not taken off. */
export function without(f: Filters, kind: Kind): Filters | null {
  const off: Partial<Record<Kind, Partial<Filters>>> = {
    field: { family: [] },
    place: { place: [], country: "", region: "" },
    visa: { sponsorship: [] },
    workplace: { workplace: [] },
    type: { jobType: [] },
    pay: { salaryMin: null },
    citizenship: { citizenship: "", clearance: "" },
  };
  const set = kind === "field" ? f.family.length > 0 : kind === "place" ? Boolean(f.place.length || f.region || f.country) : true;
  return off[kind] && set ? { ...f, ...off[kind] } : null;
}

const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const lower = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);

type Props = {
  filters: Filters;
  facets: Facets | null;
  places?: Place[]; // for the location box's suggestions
  set: (next: Filters) => void;
  start?: Kind; // the kind that is open at first; none unless a test asks
};

/** The sentence, and under it the choices for the part that is open. Nothing is open at first. */
export function FilterPanel({ filters: f, facets, places = [], set, start }: Props) {
  const [open, setOpen] = useState<Kind | null>(start ?? null);
  const more = useRef<HTMLButtonElement>(null);
  const flip = (kind: Kind) => setOpen(open === kind ? null : kind);
  const used = new Set(sentence(f).slice(4).map((p) => p.kind));

  /** Take a filter off. The × goes with it, so the focus moves to its words, or to More filters when those go too. */
  function takeOff(e: MouseEvent<HTMLButtonElement>, rest: Filters) {
    const words = e.currentTarget.previousElementSibling as HTMLElement | null;
    flushSync(() => set(rest)); // drawn at once, so it's known whether the words are still there
    (words?.isConnected ? words : more.current)?.focus();
  }

  // Escape closes the choices from anywhere in them, and puts the focus back where they are opened.
  const box = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: KeyboardEvent) => {
      const at = document.activeElement; // the body when nothing has focus: Safari doesn't focus a clicked button
      if (e.key !== "Escape" || e.defaultPrevented || !(at === document.body || box.current?.contains(at))) return;
      setOpen(null);
      more.current?.focus();
    };
    document.addEventListener("keydown", close);
    return () => document.removeEventListener("keydown", close);
  }, [open]);

  return (
    <section ref={box} className="filter-box" aria-label="Filters">
      <p className="sentence">
        {sentence(f).map((part) => {
          const rest = without(f, part.kind);
          return (
            <span key={part.kind}>
              {part.before}
              <span className="part">
                <button type="button" className="word" aria-expanded={open === part.kind} aria-controls="filter-choices"
                  title={`Change: ${KINDS.find((k) => k.kind === part.kind)?.label.toLowerCase()}`} onClick={() => flip(part.kind)}>
                  {part.words}
                  {!rest && <Arrow />}
                </button>
                {rest && (
                  <button type="button" className="off" aria-label={`Remove: ${part.words}`} title="Remove" onClick={(e) => takeOff(e, rest)}>×</button>
                )}
              </span>
            </span>
          );
        })}
        .
      </p>
      <p className="filter-bar">
        <button ref={more} type="button" className="more" aria-expanded={open !== null} aria-controls="filter-choices" onClick={() => setOpen(open ? null : "visa")}>
          {open ? "Done" : `More filters${used.size ? ` · ${used.size} on` : ""}`}
        </button>
        {changed(f) && (
          <button type="button" className="reset" onClick={() => set({ ...DEFAULTS, q: f.q, levelWords: f.levelWords })}>Reset</button>
        )}
        {/* Only an address can ask for these two, so all there is to do is take them off. */}
        {f.deadlineWithin !== null && <Chip on onClick={() => set({ ...f, deadlineWithin: null })}>{`Closes within ${f.deadlineWithin} days ×`}</Chip>}
        {f.hideReposts && <Chip on onClick={() => set({ ...f, hideReposts: false })}>No reposts ×</Chip>}
      </p>
      {open && (
        <div id="filter-choices" className="choices">
          <div className="kinds" role="group" aria-label="Kinds of filter">
            {KINDS.map(({ kind, label }) => (
              <button key={kind} type="button" aria-pressed={open === kind} onClick={() => setOpen(kind)}>
                {label}
                {used.has(kind) && <span className="dot" aria-label=" (in use)" role="img" />}
              </button>
            ))}
          </div>
          <div className="options" role="group" aria-label={KINDS.find((k) => k.kind === open)?.label}>
            <Choices kind={open} f={f} facets={facets} places={places} set={set} />
          </div>
        </div>
      )}
    </section>
  );
}

/** The small arrow after words that open something; it turns over while they are open. */
const Arrow = () => (
  <svg className="arrow" viewBox="0 0 10 6" aria-hidden="true"><path d="M1 1l4 4 4-4" /></svg>
);

/** The choices of one kind of filter. */
function Choices({ kind, f, facets, places, set }: { kind: Kind; f: Filters; facets: Facets | null; places: Place[]; set: (next: Filters) => void }) {
  const [allFields, setAllFields] = useState(false);
  const count = (facet: keyof Facets, value: string) => formatCount(facets?.[facet]?.[value]);
  /** A chip for each value of a filter that takes several. */
  const chips = <T extends string>(values: readonly T[], on: T[], facet: keyof Facets, name: (v: T) => string, pick: (next: T[]) => Partial<Filters>): ReactNode =>
    values.map((v) => (
      <Chip key={v} on={on.includes(v)} count={count(facet, v)} onClick={() => set({ ...f, ...pick(toggle(on, v)) })}>{name(v)}</Chip>
    ));
  switch (kind) {
    case "level":
      return chips(LEVELS, f.levels, "level", (v) => LEVEL_NAMES[v], (levels) => ({ levels }));
    case "field":
      return (
        <>
          {chips(FAMILIES.filter((v) => allFields || FIRST_FIELDS.includes(v) || f.family.includes(v)), f.family, "family", familyName,
            (family) => ({ family }))}
          <button type="button" className="rest" aria-expanded={allFields} onClick={() => setAllFields(!allFields)}>
            {allFields ? "Fewer fields" : `All ${FAMILIES.length} fields`}
          </button>
        </>
      );
    case "visa":
      return chips(SPONSORSHIP, f.sponsorship, "sponsorship", sponsorshipName, (sponsorship) => ({ sponsorship }));
    case "workplace":
      return chips(WORKPLACE, f.workplace, "workplace", workplaceName, (workplace) => ({ workplace }));
    case "type":
      return chips(JOB_TYPES, f.jobType, "job_type", jobTypeName, (jobType) => ({ jobType }));
    case "pay":
      return (
        <NumberBox label="Yearly salary at least" before="at least $" after="a year" step={5000} max={10_000_000}
          value={f.salaryMin} onChange={(n) => set({ ...f, salaryMin: n })} />
      );
    case "window":
      return (
        <>
          {WINDOW_CHOICES.map((w) => (
            <Chip key={w.label} on={f.window === w.value} onClick={() => set({ ...f, window: w.value })}>{w.label}</Chip>
          ))}
          <MonthBox window={f.window} onChange={(window) => set({ ...f, window })} />
          {!hasControl(f.window) && (
            <Chip on onClick={() => set({ ...f, window: DEFAULT_WINDOW })} label={`Remove the dates: ${windowName(f.window)}`}>
              {`${windowName(f.window)} ×`}
            </Chip>
          )}
        </>
      );
    case "place":
      return (
        <>
          {f.place.map((p) => (
            <Chip key={p} on onClick={() => set({ ...f, place: f.place.filter((x) => x !== p) })} label={`Remove the location ${placeName(p)}`}>
              {`${placeName(p)} ×`}
            </Chip>
          ))}
          {(f.region || f.country) && (
            <Chip on onClick={() => set({ ...f, country: "", region: "" })}>
              {`${f.region ? placeName(`US-${f.region}`) : countryName(f.country)} ×`}
            </Chip>
          )}
          <PlaceBox places={places} chosen={f.place} onAdd={(p) => set({ ...f, place: [...f.place, p] })} />
        </>
      );
    case "citizenship":
      return (
        <>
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
        </>
      );
  }
}

/** The "in one month" picker; choosing a month applies it, clearing it goes back to the default. */
function MonthBox({ window, onChange }: { window: string; onChange: (window: string) => void }) {
  const month = recentMonths().includes(window) ? window : "";
  return (
    <label>
      <span className="unseen">In one month (New York time)</span>
      <select className="month" value={month} onChange={(e) => onChange(e.target.value || DEFAULT_WINDOW)}>
        <option value="">A month…</option>
        {recentMonths().map((m) => (
          <option key={m} value={m}>{monthName(m)}</option>
        ))}
      </select>
    </label>
  );
}

/** Whether a chip or the month picker shows this window. Addresses can hold others: a day, a range of days, an old month. */
function hasControl(window: string): boolean {
  return WINDOW_CHOICES.some((w) => w.value === window) || recentMonths().includes(window);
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
