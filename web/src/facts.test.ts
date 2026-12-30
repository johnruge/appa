import { expect, test } from "vitest";
import type { JobDetail } from "./api.ts";
import { jobFacts } from "./facts.ts";

const job: JobDetail = {
  id: 1, company: "Acme", title: "Software Engineer I", location: null, url: "https://x.example/1", ats: null,
  level: "entry", years_min: null, years_max: null, sponsorship: "yes", citizenship: "not_mentioned", clearance: "not_mentioned",
  workplace: "remote", country: "US", region: null, job_type: "unknown", family: null, salary_min: null, salary_max: null,
  salary_currency: null, deadline: "2027-01-15", start_date: "June 2027", start_immediately: true, posted_at: null,
  first_seen_at: null, dropped_at: null, closed_at: null, repost_of: null, reposted: false, closed: false,
  duties: [], asks: [],
};

const values = (j: JobDetail) => Object.fromEntries(jobFacts(j).map((f) => [f.label, f.value]));

test("pay, experience, level and visa always show; the rest only when the posting gives them", () => {
  expect(values(job)).toEqual({
    Pay: "Not stated", Experience: "Not stated", Level: "Entry", Visa: "Explicitly sponsors visas", Location: "United States",
    Workplace: "Remote", "Apply by": "Jan 15, 2027", Start: "June 2027 · Start immediately",
  });
  const bare: JobDetail = { ...job, country: null, sponsorship: "unknown", workplace: "unknown", deadline: null, start_date: null, start_immediately: false };
  expect(Object.keys(values(bare))).toEqual(["Pay", "Experience", "Level", "Visa"]);
  expect(values({ ...job, citizenship: "required", clearance: "preferred" })).toMatchObject({ Citizenship: "U.S. citizenship required", Clearance: "Preferred" });
});

test("a posting that hasn't been read is never said to leave something out", () => {
  const unread = values({ ...job, sponsorship: "unknown", posting_read: false });
  for (const label of ["Pay", "Experience", "Visa"]) expect(unread[label], label).toBe("Not read yet");
  expect(unread.Level).toBe("Entry"); // what the title says is still shown
  expect(values({ ...job, posting_read: false }).Visa).toBe(values(job).Visa); // a source's own label counts
});
