import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import { FilterPanel, inUse, lastMonths } from "./FilterPanel.tsx";
import { DEFAULTS, readFilters } from "./filters.ts";

/** The filter panel's markup for an address. */
function panel(search: string, facets: Parameters<typeof FilterPanel>[0]["facets"] = null, startOpen = true): string {
  return renderToStaticMarkup(createElement(FilterPanel, { filters: readFilters(search), facets, set: () => {}, startOpen }));
}

test("this week from the address shows as a pressed chip", () => {
  expect(panel("?window=week")).toContain('aria-pressed="true">This week</button>');
  expect(panel("?window=week")).toContain('aria-pressed="false">Any time</button>');
});

test("the closing and repost rows are gone", () => {
  expect(panel("")).not.toContain("Closing");
  expect(panel("")).not.toContain("Hide reposts");
});

test("a chip's count is a separate word for screen readers", () => {
  const facets = { level: { new_grad: 1204 }, family: {}, sponsorship: {}, workplace: {}, job_type: {} };
  expect(panel("", facets)).toContain('New grad <span class="count">1,204</span>');
});

test("there are no date boxes, but dates in an older address still show and can be taken off", () => {
  const plain = renderToStaticMarkup(createElement(FilterPanel, { filters: DEFAULTS, facets: null, set: () => {}, startOpen: true }));
  expect(plain).not.toContain('type="date"');
  expect(plain).not.toContain("Remove the dates");
  const old = readFilters("?window=2026-12-01..2026-12-20");
  const html = renderToStaticMarkup(createElement(FilterPanel, { filters: old, facets: null, set: () => {}, startOpen: true }));
  expect(html).toContain("from Dec 1, 2026 to Dec 20, 2026 ×");
});

test("the month picker lists this month and the ones before it, across a new year", () => {
  expect(lastMonths("2026-02", 4)).toEqual(["2026-02", "2026-01", "2025-12", "2025-11"]);
});

test("the default window shows as 3 months", () => {
  expect(panel("")).toContain('aria-pressed="true">3 months</button>');
});

test("folded, the panel shows only the filters in use, each removable", () => {
  const html = panel("?sponsorship=yes&workplace=remote", null, false);
  expect(html).not.toContain("filter-rows\" class");
  expect(html).toContain("New grad ×");
  expect(html).toContain("Dropped in the last 3 months ×");
  expect(html).toContain("Explicitly sponsors visas ×");
  expect(html).toContain("Remote ×");
  expect(html).not.toContain("Hybrid");
});

test("taking off a filter leaves the others", () => {
  const f = readFilters("?sponsorship=yes&citizenship=not_mentioned&clearance=not_mentioned");
  const used = inUse(f);
  expect(used.map((u) => u.label)).toEqual(["New grad", "Entry", "Dropped in the last 3 months", "Explicitly sponsors visas", "Open to all"]);
  const open = used.find((u) => u.label === "Open to all");
  expect(open?.without).toEqual({ ...f, citizenship: "", clearance: "" });
  expect(inUse({ ...DEFAULTS, window: "all", levels: [] })).toEqual([]);
});

test("visa chips start with not stated; citizenship offers open to all and the two requirements", () => {
  const html = panel("?citizenship=required");
  expect(html.indexOf("Not stated")).toBeLessThan(html.indexOf("Explicitly sponsors visas"));
  expect(html).toContain('aria-pressed="true">U.S. citizenship required</button>');
  expect(html).toContain('aria-pressed="false">Clearance required</button>');
});
