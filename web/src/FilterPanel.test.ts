import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { FilterPanel, type Kind, lastMonths, sentence, without } from "./FilterPanel.tsx";
import { readFilters } from "./filters.ts";

type Facets = Parameters<typeof FilterPanel>[0]["facets"];

/** The filters' markup for an address, with one kind of filter open or none. */
function panel(search: string, start?: Kind, facets: Facets = null): string {
  return renderToStaticMarkup(createElement(FilterPanel, { filters: readFilters(search), facets, set: () => {}, start }));
}

/** The sentence for an address, as someone reads it. */
const said = (search: string) => sentence(readFilters(search)).map((p) => p.before + p.words).join("");

test("the filters start as one sentence with nothing open", () => {
  expect(said("")).toBe("New grad and entry-level jobs in any field, anywhere, dropped in the last 3 months");
  const html = panel("");
  expect(html).not.toContain('class="chip"');
  expect(html).not.toContain('aria-expanded="true"');
  expect(html).toContain("More filters");
  expect(html).not.toContain("Reset");
});

test("the sentence says every filter in use, and long lists are cut", () => {
  expect(said("?level=all&window=all")).toBe("All jobs in any field, anywhere, dropped any time");
  expect(said("?level=new_grad,entry,intern,mid&family=software,healthcare,legal&place=US-NY/New%20York,US-CA")).toBe(
    "New grad, entry-level and 2 more jobs in software, legal and healthcare, in New York, NY or California, dropped in the last 3 months");
  expect(said("?sponsorship=yes&workplace=remote,hybrid&job_type=full_time&salary_min=80000&citizenship=not_mentioned&clearance=not_mentioned"))
    .toContain(", explicitly sponsors visas, remote or hybrid, full time, $80,000+ a year, open to all citizenships");
});

test("what someone set has an × in the sentence; the rest has an arrow", () => {
  expect(panel("")).not.toContain("Remove: ");
  expect(panel("").match(/class="arrow"/g)).toHaveLength(4);
  const html = panel("?family=software&place=US-CA&workplace=remote");
  expect([...html.matchAll(/aria-label="Remove: ([^"]*)"/g)].map((m) => m[1])).toEqual(["software", "California", "remote"]);
  expect(html.match(/class="arrow"/g)).toHaveLength(2); // level and dropped, which are changed and never taken off
  expect(html).toContain("More filters · 1 on");
});

test("taking one filter off leaves the others", () => {
  const f = readFilters("?family=software&place=US-CA&sponsorship=yes&workplace=remote&job_type=full_time&salary_min=80000&citizenship=required&clearance=required&level=intern&window=week");
  const left = (kind: Kind) => sentence(without(f, kind) ?? f).slice(4).map((p) => p.kind);
  const extra: Kind[] = ["visa", "workplace", "type", "pay", "citizenship"];
  for (const kind of extra) expect(left(kind)).toEqual(extra.filter((k) => k !== kind));
  expect(without(f, "field")).toEqual({ ...f, family: [] });
  expect(without(f, "place")).toEqual({ ...f, place: [], country: "", region: "" });
  expect([without(f, "level"), without(f, "window"), without(readFilters(""), "field"), without(readFilters(""), "place")]).toEqual([null, null, null, null]);
});

test("only one kind of choice shows at a time", () => {
  const html = panel("?window=week", "window");
  expect(html).toContain('aria-pressed="true">This week</button>');
  expect(html).toContain('aria-pressed="false">Any time</button>');
  expect(html).not.toContain("Senior");
  expect(html).not.toContain("Hybrid");
  expect(html).toContain("Reset");
});

test("a kind in use is marked, unless the sentence always says it", () => {
  expect(panel("", "visa")).not.toContain("(in use)");
  expect(panel("?workplace=remote", "visa").match(/\(in use\)/g)).toHaveLength(1);
});

test("fields start with the common ones and any already picked, not all 23", () => {
  const html = panel("?family=legal", "field");
  expect(html.match(/class="chip"/g)).toHaveLength(11);
  expect(html).toContain('aria-pressed="true">Legal</button>');
  expect(html).toContain("All 23 fields");
  expect(html).not.toContain("Retail");
});

test("a chip's count is a separate word for screen readers", () => {
  const facets = { level: { new_grad: 1204 }, family: {}, sponsorship: {}, workplace: {}, job_type: {} };
  expect(panel("", "level", facets)).toContain('New grad <span class="count">1,204</span>');
});

test("there are no date boxes, but dates in an older address still show and can be taken off", () => {
  expect(panel("", "window")).not.toContain('type="date"');
  expect(panel("", "window")).not.toContain("Remove the dates");
  expect(panel("?window=2026-12-01..2026-12-20", "window")).toContain("from Dec 1, 2026 to Dec 20, 2026 ×");
});

test("filters only an address can set can be taken off", () => {
  const html = panel("?hide_reposts=1&deadline_within=7");
  expect(html).toContain("No reposts ×");
  expect(html).toContain("Closes within 7 days ×");
});

test("the month picker lists this month and the ones before it, across a new year", () => {
  expect(lastMonths("2026-02", 4)).toEqual(["2026-02", "2026-01", "2025-12", "2025-11"]);
});

test("visa choices start with not stated; citizenship offers open to all and the two requirements", () => {
  const visa = panel("", "visa");
  expect(visa.indexOf("Not stated")).toBeLessThan(visa.indexOf("Explicitly sponsors visas"));
  const html = panel("?citizenship=required", "citizenship");
  expect(html).toContain('aria-pressed="true">U.S. citizenship required</button>');
  expect(html).toContain('aria-pressed="false">Clearance required</button>');
});
