import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import type { Job } from "./api.ts";
import { Results } from "./BoardPage.tsx";
import type { Board } from "./useBoard.ts";

const job: Job = {
  id: 7, company: "Acme", title: "Analyst I", location: "Chicago, IL", url: "https://x.example/7", ats: null,
  level: "entry", years_min: null, years_max: null, sponsorship: "unknown", citizenship: "not_mentioned",
  clearance: "not_mentioned", workplace: "onsite", country: "US", region: "IL", job_type: "full_time",
  family: "finance_accounting", salary_min: null, salary_max: null, salary_currency: null, deadline: null,
  start_date: null, start_immediately: false, posted_at: null, first_seen_at: null, dropped_at: null,
  closed_at: null, repost_of: null, reposted: false, closed: false,
};
const base: Board = { jobs: [], cursor: null, reading: null, total: null, loading: false, problem: "", scrollY: 0 };

/** The list's markup for a board state. */
function list(board: Partial<Board>): string {
  const props = { board: { ...base, ...board }, now: new Date(), remember: () => {}, more: () => {}, again: () => {} };
  return renderToStaticMarkup(createElement(Results, props));
}

test("a next page that fails says so at the end of the list, after the jobs", () => {
  const html = list({ jobs: [job], cursor: "abc", total: 80, problem: "Can't reach the job board." });
  expect(html.indexOf("Can&#x27;t reach")).toBeGreaterThan(html.indexOf("Analyst I"));
  expect(html).toContain('role="alert"');
  expect(html).toContain("80 jobs, newest first");
  expect(html).not.toContain("Show more");
});

test("a first page that fails says so in the status line", () => {
  const html = list({ problem: "Too many requests from your network." });
  expect(html).toMatch(/role="status" class="problem">Too many requests/);
  expect(html).not.toContain('role="alert"');
});

test("no matches and loading have their own lines", () => {
  expect(list({ total: 0 })).toContain("No jobs match.");
  expect(list({ loading: true })).toContain("Loading jobs…");
});

test("posting text is escaped, never markup", () => {
  const html = list({ jobs: [{ ...job, title: "<img src=x onerror=alert(1)>" }], total: 1 });
  expect(html).not.toContain("<img");
  expect(html).toContain("&lt;img src=x");
});
