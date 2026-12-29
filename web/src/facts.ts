// The facts on a job's page, each with the evidence quotes the tagger recorded for it.

import type { Evidence, JobDetail } from "./api.ts";
import { familyName, formatDay, formatSalary, formatYears, jobTypeName, levelName, place, sponsorshipName, workplaceName } from "./format.ts";

export type Fact = { label: string; value: string; evidence: Evidence[] };

const CITIZENSHIP: Record<string, string> = { required: "U.S. citizenship required" };
const CLEARANCE: Record<string, string> = { required: "Required", preferred: "Preferred" };

const UNREAD = "Not read yet";

/** Every fact about a job, in reading order; evidence is matched to a fact by its tag name. "Not stated" is said
only of a posting appa has read: before that, a fact it doesn't have is "Not read yet". */
export function jobFacts(job: JobDetail): { facts: Fact[]; other: Evidence[] } {
  const missing = (words: string) => (job.posting_read === false ? UNREAD : words);
  const rows: [string, string, string[]][] = [
    ["Level", job.level === "mixed" ? "Mixed: the title and the years asked disagree"
      : job.level === "any" ? "Any level: the years asked run from none to senior"
      : (job.levels?.length ?? 0) > 1 ? `${levelName(job.level)}, also open to ${job.levels!.filter((l) => l !== job.level).map((l) => levelName(l).toLowerCase()).join(" and ")}`
      : levelName(job.level), ["level"]],
    ["Experience", formatYears(job.years_min, job.years_max) || missing("Not stated"), ["years", "years_min", "years_max", "experience"]],
    ["Visa", job.sponsorship === "unknown" ? missing(sponsorshipName("unknown")) : sponsorshipName(job.sponsorship), ["sponsorship"]],
    ["Citizenship", job.citizenship === "not_mentioned" ? missing("Not mentioned") : CITIZENSHIP[job.citizenship] ?? job.citizenship, ["citizenship"]],
    ["Clearance", job.clearance === "not_mentioned" ? missing("Not mentioned") : CLEARANCE[job.clearance] ?? job.clearance, ["clearance"]],
    ["Workplace", job.workplace === "unknown" ? missing(workplaceName("unknown")) : workplaceName(job.workplace), ["workplace"]],
    ["Location", place(job) || "Not stated", ["location", "country", "region", "place"]],
    ["Job type", job.job_type === "unknown" ? missing(jobTypeName("unknown")) : jobTypeName(job.job_type), ["job_type"]],
    ["Field", job.family ? familyName(job.family) : "Not sorted", ["family"]],
    ["Salary", formatSalary(job.salary_min, job.salary_max, job.salary_currency) || missing("Not posted"), ["salary", "salary_min", "salary_max", "salary_currency"]],
    ["Apply by", job.deadline ? formatDay(job.deadline) : missing("Not stated"), ["deadline"]],
    ["Start", startText(job) || missing("Not stated"), ["start_date", "start_immediately", "start"]],
  ];
  const used = new Set<Evidence>();
  const facts = rows.map(([label, value, tags]) => {
    const evidence = (job.evidence ?? []).filter((e) => tags.includes(e.tag));
    evidence.forEach((e) => used.add(e));
    return { label, value, evidence };
  });
  return { facts, other: (job.evidence ?? []).filter((e) => !used.has(e)) };
}

/** The start date as written, and whether it says to start right away; "" when neither. */
function startText(job: JobDetail): string {
  return [job.start_date?.trim(), job.start_immediately ? "Start immediately" : ""].filter(Boolean).join(" · ");
}
