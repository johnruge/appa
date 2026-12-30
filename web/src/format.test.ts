import { expect, test } from "vitest";
import type { Job } from "./api.ts";
import { ago, rowFacts, formatDay, formatSalary, formatYears, jobsCount, safeLink, todayInNewYork } from "./format.ts";

const now = new Date("2026-12-28T15:00:00Z");

test("ago", () => {
  expect(ago(null, now)).toBe("");
  expect(ago("not a time", now)).toBe("");
  expect(ago("2026-12-28T14:59:40Z", now)).toBe("just now");
  expect(ago("2026-12-28T14:48:00Z", now)).toBe("12 min ago");
  expect(ago("2026-12-28T12:00:00Z", now)).toBe("3 h ago");
  expect(ago("2026-12-27T00:00:00Z", now)).toBe("39 h ago");
  expect(ago("2026-12-20T15:00:00Z", now)).toBe("8 d ago");
  expect(ago("2026-10-01T15:00:00Z", now)).toBe("Oct 1, 2026");
});

test("years", () => {
  expect(formatYears(null, null)).toBe("");
  expect(formatYears(0, 1)).toBe("0–1 yrs");
  expect(formatYears(0, null)).toBe("0 yrs");
  expect(formatYears(3, null)).toBe("3+ yrs");
  expect(formatYears(1, 1)).toBe("1 yr");
  expect(formatYears(2, 2)).toBe("2 yrs");
  expect(formatYears(null, 2)).toBe("up to 2 yrs");
});

test("salary", () => {
  expect(formatSalary(null, null, "USD")).toBe("");
  expect(formatSalary(80000, 100000, "USD")).toBe("$80k–100k");
  expect(formatSalary(85500, null, "USD")).toBe("from $85.5k");
  expect(formatSalary(null, 60000, "EUR")).toBe("up to €60k");
  expect(formatSalary(70000, 70000, null)).toBe("70k");
  expect(formatSalary(50000, 60000, "SEK")).toBe("50k–60k SEK");
  expect(formatSalary(1_200_000, 1_500_000, "INR")).toBe("₹1.2M–1.5M");
});

test("days never shift", () => {
  expect(formatDay("2026-12-27")).toBe("Dec 27, 2026");
  expect(formatDay(null)).toBe("");
  expect(todayInNewYork(new Date("2026-12-28T03:00:00Z"))).toBe("2026-12-27"); // still the 27th in New York
});

test("only web links are links", () => {
  expect(safeLink("https://boards.greenhouse.io/acme/jobs/1")).toBe("https://boards.greenhouse.io/acme/jobs/1");
  expect(safeLink("javascript:alert(1)")).toBeNull();
  expect(safeLink("data:text/html,hi")).toBeNull();
  expect(safeLink("/relative")).toBeNull();
  expect(safeLink("")).toBeNull();
});

test("jobs count", () => {
  expect(jobsCount(1)).toBe("1 job");
  expect(jobsCount(1204)).toBe("1,204 jobs");
  expect(jobsCount(10_000)).toBe("10,000+ jobs");
});

const job: Job = {
  id: 1, company: "Acme", title: "Software Engineer I", location: "New York, NY", url: "https://x.example/1", ats: "greenhouse",
  level: "entry", years_min: 0, years_max: 2, sponsorship: "yes", citizenship: "not_mentioned", clearance: "not_mentioned",
  workplace: "hybrid", country: "US", region: "NY", job_type: "full_time", family: "software", salary_min: 90000,
  salary_max: 120000, salary_currency: "USD", deadline: null, start_date: null, start_immediately: null, posted_at: null,
  first_seen_at: "2026-12-28T12:00:00Z", dropped_at: "2026-12-28T12:00:00Z", closed_at: null, repost_of: null,
  reposted: false, closed: false,
};

test("facts line", () => {
  expect(rowFacts(job, now)).toEqual({ where: "New York, NY", workplace: "Hybrid", terms: "entry · 0–2 yrs · sponsors visas · $90k–120k", when: "3 h ago" });
});

test("facts line leaves out what wasn't said", () => {
  const bare: Job = { ...job, location: null, region: null, country: null, workplace: "unknown", level: "unconfirmed",
    years_min: null, years_max: null, sponsorship: "unknown", salary_min: null, salary_max: null, dropped_at: null };
  expect(rowFacts(bare, now)).toEqual({ where: "", workplace: "", terms: "", when: "" });
  expect(rowFacts({ ...bare, level: "mixed", sponsorship: "no", country: "US" }, now)).toMatchObject({ where: "United States", terms: "mixed signals · doesn't sponsor visas" });
});
