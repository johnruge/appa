import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import type { JobDetail } from "./api.ts";
import { Posting } from "./JobPage.tsx";

const job: JobDetail = {
  id: 7, company: "Acme", title: "Analyst I", location: null, url: "https://x.example/7", ats: null, level: "entry",
  years_min: 0, years_max: 1, sponsorship: "unknown", citizenship: "not_mentioned", clearance: "not_mentioned",
  workplace: "unknown", country: "US", region: null, job_type: "unknown", family: null, salary_min: null, salary_max: null,
  salary_currency: null, deadline: null, start_date: null, start_immediately: false, posted_at: null, first_seen_at: null,
  dropped_at: null, closed_at: null, repost_of: null, reposted: false, closed: false, posting_read: true,
  duties: ["Build <b>reports</b> for the team."], asks: ["Comfort with SQL."],
};
const page = (changes: Partial<JobDetail> = {}) => renderToStaticMarkup(createElement(Posting, { job: { ...job, ...changes } }));

test("the page gives the main points as plain text, and Apply goes to the employer's page", () => {
  const html = page();
  expect(html).toContain("<h2>What you&#x27;d do</h2><ul><li>Build &lt;b&gt;reports&lt;/b&gt; for the team.</li></ul>");
  expect(html).toContain("<h2>What they ask for</h2><ul><li>Comfort with SQL.</li></ul>");
  expect(html.match(/href="https:\/\/x\.example\/7"/g)).toHaveLength(2);
  expect(html.match(/apply-button/g)).toHaveLength(2); // at the top and at the end
  expect(html).toContain("Opens x.example");
  expect(page({ more_points: 4 })).toContain("4 more points in the full posting on x.example");
  expect(page({ more_points: 1 })).toContain("1 more point in the full posting on x.example");
});

test("a job with no points keeps its facts and Apply, and one not read yet says so", () => {
  const html = page({ duties: [], asks: [] });
  expect(html).not.toContain("<h2>");
  expect(html).toContain("0–1 yrs");
  expect(html.match(/apply-button/g)).toHaveLength(1); // one is enough on a page this short
  expect(page({ duties: undefined, asks: undefined, posting_read: false })).toContain("hasn&#x27;t read this posting yet");
});

test("a closed job or one with an unsafe link has no Apply", () => {
  expect(page({ closed: true })).not.toContain("apply-button");
  expect(page({ closed: true })).toContain("taken this job down");
  expect(page({ url: "javascript:alert(1)" })).not.toContain("apply-button");
});
