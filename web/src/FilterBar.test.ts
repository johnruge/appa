import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { buttonWords, cleared, FilterBar, type Kind, lastMonths, windowName } from "./FilterBar.tsx";
import { readFilters } from "./filters.ts";

type Props = Parameters<typeof FilterBar>[0];

/** The filters' markup for an address, with one list open or none. */
function bar(search: string, more: Partial<Props> = {}): string {
  return renderToStaticMarkup(createElement(FilterBar, { filters: readFilters(search), facets: null, set: () => {}, ...more }));
}

/** The words on each button in the row, with * on those that are on. */
function buttons(search: string): string[] {
  return [...bar(search).matchAll(/<button type="button" class="pill( all)?"([^>]*)>([^<]*)/g)].map((m) => (m[2]?.includes("data-on") ? "*" : "") + m[3]);
}

/** The choices in an open list, with * on those that are on. */
function choices(html: string): string[] {
  return [...html.matchAll(/<input type="(?:checkbox|radio)"([^>]*)\/><span>([^<]*)/g)].map((m) => (m[1]?.includes("checked") ? "*" : "") + m[2]);
}

test("the row has six filters and All filters, and nothing is open at first", () => {
  expect(buttons("")).toEqual(["*New grad, Entry", "Field", "Location", "*Last 3 months", "Visa", "Workplace", "All filters"]);
  expect(bar("")).not.toContain('role="dialog"');
  expect(bar("")).not.toContain("Reset");
});

test("a button that is on says what it is set to, or how many when that is long", () => {
  expect(buttons("?level=all&window=all").slice(0, 4)).toEqual(["Level", "Field", "Location", "Dropped"]);
  expect(buttons("?level=new_grad,entry,intern&family=software&place=US-NY/New%20York,US-CA&sponsorship=yes&workplace=remote,hybrid")).toEqual([
    "*Level · 3", "*Software", "*Location · 2", "*Last 3 months", "*Sponsors visas", "*Remote, Hybrid", "All filters",
  ]);
  expect(bar("?family=software")).toContain('aria-label="Field: Software"');
});

test("a phone has three buttons that fit, and Filters holds every filter and what it is set to", () => {
  const words = (html: string) => [...html.matchAll(/class="words">([^<]*)/g)].map((m) => m[1]);
  expect(words(bar("", { phone: true }))).toEqual(["Level · 2", "Location"]);
  expect(words(bar("?level=intern&place=US-CA&family=software", { phone: true }))).toEqual(["Intern", "California"]);
  expect(bar("", { phone: true })).toContain(">Filters · 2</button>");
  expect(bar("?level=all&window=all", { phone: true })).toContain(">Filters</button>");
  const all = bar("?family=software", { phone: true, start: "all" });
  const lines = [...all.matchAll(/<summary><span>([^<]*)<\/span><span class="set">([^<]*)/g)].map((m) => `${m[1]}: ${m[2]}`);
  expect(lines).toEqual(["Level: New grad, Entry", "Field: Software", "Location: Any", "Dropped: Last 3 months", "Visa: Any", "Workplace: Any",
    "Job type: Any", "Pay: Any", "Citizenship: Any"]);
});

test("a filter from All filters gets a button in the row while it is on", () => {
  expect(buttons("?job_type=full_time&salary_min=80000&citizenship=not_mentioned&clearance=not_mentioned").slice(6)).toEqual([
    "*Full time", "*$80,000+", "*Open to all", "All filters",
  ]);
});

test("one list opens at a time, with counts, a reset and a way to the jobs", () => {
  const facets = { level: { new_grad: 1204 }, family: {}, sponsorship: {}, workplace: {}, job_type: {} };
  const html = bar("", { start: "level", facets, total: 1099 });
  expect(html.match(/role="dialog"/g)).toHaveLength(1);
  expect(choices(html).slice(0, 3)).toEqual(["*New grad", "*Entry", "Intern"]);
  expect(html).toContain('<span>New grad</span><span class="count">1,204</span>');
  expect(html).toContain("Show 1,099 jobs");
  expect(bar("", { start: "level", total: 0 })).toContain("No jobs match");
  expect(bar("", { start: "level" })).toContain("Show jobs");
});

test("resetting one filter leaves the others", () => {
  const f = readFilters("?family=software&place=US-CA&sponsorship=yes&workplace=remote&job_type=full_time&salary_min=80000&citizenship=required&clearance=required&level=intern&window=week");
  const kinds: Kind[] = ["field", "place", "visa", "workplace", "type", "pay", "citizenship"];
  for (const kind of kinds) expect(kinds.filter((k) => !buttonWords(cleared(f, kind), k).on)).toEqual([kind]);
  expect(cleared(f, "level")).toEqual({ ...f, levels: readFilters("").levels });
  expect(cleared(f, "window")).toEqual({ ...f, window: "90d" });
});

test("dates only an address can give still show as the choice that is on", () => {
  expect(choices(bar("?window=2026-12-01..2026-12-20", { start: "window" }))[0]).toBe("*Dec 1, 2026 to Dec 20, 2026");
  expect(bar("", { start: "window" })).not.toContain('type="date"');
  expect(["7d", "2026-11", "2026-12-20"].map(windowName)).toEqual(["Last 7 days", "November 2026", "Dec 20, 2026"]);
});

test("filters only an address can set can be taken off", () => {
  const html = bar("?hide_reposts=1&deadline_within=7");
  expect(html).toContain("No reposts ×");
  expect(html).toContain("Closes within 7 days ×");
});

test("when a job dropped runs from any time to one month", () => {
  const html = bar("", { start: "window" });
  expect(choices(html)).toEqual(["Any time", "Last 24 hours", "Last 3 days", "This week", "This month", "*Last 3 months"]);
  expect(html.indexOf("A specific month…")).toBeGreaterThan(html.indexOf("Last 3 months</span>"));
  const month = lastMonths(new Date().toISOString().slice(0, 7), 4)[3]!;
  const chosen = bar(`?window=${month}`, { start: "window" });
  expect(choices(chosen).filter((c) => c.startsWith("*"))).toEqual([]);
  expect(chosen).toMatch(/aria-label="A specific month"[^>]*checked/);
});

test("the location list is a box to type in and the places that are picked", () => {
  const places = [{ place: "US-NY", jobs: 300 }, { place: "US-NY/New York", jobs: 250 }];
  expect(bar("", { start: "place", places })).toContain('placeholder="City or state"');
  expect(choices(bar("", { start: "place", places }))).toEqual([]);
  expect(choices(bar("?place=US-NY/New%20York,US-CA", { start: "place", places }))).toEqual(["*New York, NY", "*California"]);
});

test("pay is an amount to type or step, and its button stays while its list is open", () => {
  expect(bar("?salary_min=85000", { start: "pay" })).toContain('value="85,000"');
  expect(bar("", { start: "pay" })).toContain('placeholder="Any"');
  expect(buttons("")).not.toContain("Pay");
});

test("the month picker lists this month and the ones before it, across a new year", () => {
  expect(lastMonths("2026-02", 4)).toEqual(["2026-02", "2026-01", "2025-12", "2025-11"]);
});

test("visa choices start with not stated; citizenship offers open to all and the two requirements", () => {
  expect(choices(bar("", { start: "visa" }))).toEqual(["Not stated", "Explicitly sponsors visas", "Explicitly doesn&#x27;t sponsor visas"]);
  expect(choices(bar("?citizenship=required", { start: "citizenship" }))).toEqual(["Open to all", "*U.S. citizenship required", "Clearance required"]);
});
