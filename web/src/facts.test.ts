import { expect, test } from "vitest";
import type { JobDetail } from "./api.ts";
import { jobFacts } from "./facts.ts";

const job: JobDetail = {
  id: 1, company: "Acme", title: "Software Engineer I", location: null, url: "https://x.example/1", ats: null,
  level: "entry", years_min: null, years_max: null, sponsorship: "yes", citizenship: "not_mentioned", clearance: "not_mentioned",
  workplace: "remote", country: "US", region: null, job_type: "unknown", family: null, salary_min: null, salary_max: null,
  salary_currency: null, deadline: "2027-01-15", start_date: "June 2027", start_immediately: true, posted_at: null,
  first_seen_at: null, dropped_at: null, closed_at: null, repost_of: null, reposted: false, closed: false,
  last_checked_at: null, sources: [],
  evidence: [
    { tag: "level", value: "entry", rule: "title_level_1", snippet: "Software Engineer I" },
    { tag: "sponsorship", value: "yes", rule: "sponsors_visa", snippet: "We sponsor H-1B visas." },
    { tag: "something_new", value: "x", rule: "r", snippet: "q" },
  ],
};

test("evidence goes with its fact, and the rest is kept", () => {
  const { facts, other } = jobFacts(job);
  const by = Object.fromEntries(facts.map((f) => [f.label, f]));
  expect(by.Level?.value).toBe("Entry");
  expect(by.Level?.evidence.map((e) => e.rule)).toEqual(["title_level_1"]);
  expect(by.Visa?.evidence).toHaveLength(1);
  expect(by.Location?.value).toBe("US");
  expect(by["Apply by"]?.value).toBe("Jan 15, 2027");
  expect(by.Start?.value).toBe("June 2027 · Start immediately");
  expect(by.Experience?.value).toBe("Not stated");
  expect(other.map((e) => e.tag)).toEqual(["something_new"]);
});

test("a posting that hasn't been read is never said to leave something out", () => {
  const values = (j: JobDetail) => Object.fromEntries(jobFacts(j).facts.map((f) => [f.label, f.value]));
  const bare: JobDetail = { ...job, sponsorship: "unknown", workplace: "unknown", deadline: null, start_date: null, start_immediately: false };
  const unread = values({ ...bare, posting_read: false });
  for (const label of ["Experience", "Visa", "Citizenship", "Clearance", "Workplace", "Job type", "Salary", "Apply by", "Start"]) {
    expect(unread[label], label).toBe("Not read yet");
  }
  expect(unread.Level).toBe("Entry"); // what the title says is still shown
  const read = values({ ...bare, posting_read: true });
  expect(Object.values(read)).not.toContain("Not read yet");
  expect(read.Experience).toBe("Not stated");
  expect(read.Salary).toBe("Not posted");
  expect(values({ ...job, posting_read: false }).Visa).toBe(values(job).Visa); // a source's own label counts
});
