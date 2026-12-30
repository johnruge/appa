import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import type { Job } from "./api.ts";
import { Results } from "./BoardPage.tsx";
import { pageCount, pageNumbers } from "./Pager.tsx";
import type { Board } from "./useBoard.ts";

const job: Job = {
  id: 7, company: "Acme", title: "Analyst I", location: "Chicago, IL", url: "https://x.example/7", ats: null,
  level: "entry", years_min: null, years_max: null, sponsorship: "unknown", citizenship: "not_mentioned",
  clearance: "not_mentioned", workplace: "onsite", country: "US", region: "IL", job_type: "full_time",
  family: "finance_accounting", salary_min: null, salary_max: null, salary_currency: null, deadline: null,
  start_date: null, start_immediately: false, posted_at: null, first_seen_at: null, dropped_at: null,
  closed_at: null, repost_of: null, reposted: false, closed: false,
};
const base: Board = { jobs: [], reading: null, total: null, loading: false, problem: "", scroll: { page: 0, table: 0 } };

/** The list's markup for a board state. */
function list(board: Partial<Board>, page = 1): string {
  const props = {
    board: { ...base, ...board }, now: new Date(), remember: () => {}, again: () => {}, page,
    address: (n: number) => `/?page=${n}`, onTurn: () => {},
  };
  return renderToStaticMarkup(createElement(Results, props));
}

test("a middle page says where it is and links to the pages around it", () => {
  const html = list({ jobs: [job], total: 480 }, 5);
  expect(html).toContain("480 jobs, newest first · page 5 of 10");
  expect(html).toContain('href="/?page=4" class="boxed" aria-label="Previous page"');
  expect(html).toContain('href="/?page=6" class="boxed" aria-label="Next page"');
  expect(html).toMatch(/aria-label="Page 5" aria-current="page"/);
  expect(html).not.toContain("Show more");
});

test("the first page has no Previous, the last no Next, and a single page no links at all", () => {
  expect(list({ jobs: [job], total: 480 }, 1)).not.toContain("Previous page");
  expect(list({ jobs: [job], total: 480 }, 10)).not.toContain("Next page");
  const one = list({ jobs: [job], total: 50 });
  expect(one).not.toContain('aria-label="Pages"');
  expect(one).toContain("50 jobs, newest first<");
});

test("a page past the end says so and offers the first", () => {
  const html = list({ total: 60 }, 9);
  expect(html).toContain("There is no page 9.");
  expect(html).toContain('href="/?page=1"');
});

test("the page numbers: the ends, this one and its neighbours, and gaps only where they save room", () => {
  expect(pageNumbers(1, 3)).toEqual([1, 2, 3]);
  expect(pageNumbers(1, 60)).toEqual([1, 2, 0, 60]);
  expect(pageNumbers(4, 60)).toEqual([1, 2, 3, 4, 5, 0, 60]);
  expect(pageNumbers(30, 60)).toEqual([1, 0, 29, 30, 31, 0, 60]);
  expect(pageNumbers(60, 60)).toEqual([1, 0, 59, 60]);
  expect([0, 1, 50, 51, 2975, 10_000].map(pageCount)).toEqual([1, 1, 1, 2, 60, 200]);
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

test("the title opens the job here, and only Apply goes to the employer's page", () => {
  const html = list({ jobs: [job], total: 1 });
  const links = [...html.matchAll(/<a ([^>]*)>([^<]*)<\/a>/g)].map(([, attributes = "", words = ""]) => ({ attributes, words }));
  expect(links.map((l) => l.words)).toEqual(["Analyst I", "Apply"]);
  const [title, apply] = links.map((l) => l.attributes);
  expect(title).toBe('href="/job/7"');
  expect(apply).toContain('href="https://x.example/7"');
  expect(apply).toContain('rel="noopener noreferrer"');
  expect(apply).toContain("Apply: Analyst I at Acme");
});

test("a job with no usable link, or one that has closed, has no Apply button", () => {
  expect(list({ jobs: [{ ...job, url: "javascript:alert(1)" }], total: 1 })).not.toContain("apply-button");
  const closed = list({ jobs: [{ ...job, closed: true }], total: 1 });
  expect(closed).not.toContain("apply-button");
  expect(closed).toContain('href="/job/7"');
});

test("best match first: says so, and why each job is there", () => {
  const html = list({ jobs: [{ ...job, why: ["GAAP", "journal"], copies: 2 }], total: 300 }, 1);
  expect(html).toContain("Shared: GAAP, journal");
  expect(html).toContain("and 2 more openings");
  const props = { board: { ...base, jobs: [job], total: 300 }, match: true, now: new Date(), remember: () => {}, again: () => {}, page: 1, address: () => "/", onTurn: () => {} };
  const best = renderToStaticMarkup(createElement(Results, props));
  expect(best).toContain("Your 300 best matches · page 1 of 6");
  expect(best).not.toContain("Shared:"); // nothing to say when the server gives no reason
});
