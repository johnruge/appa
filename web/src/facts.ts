// The facts at the top of a job's page: what someone needs to know before opening the employer's page.

import type { JobDetail } from "./api.ts";
import { formatDay, formatSalary, formatYears, jobTypeName, levelName, place, sponsorshipName, workplaceName } from "./format.ts";

export type Fact = { label: string; value: string };

const UNREAD = "Not read yet";

/** Pay, experience, level and visa always, since a missing one matters too; the others only when the posting gives them.
"Not stated" is said only of a posting appa has read: before that, a fact it doesn't have is "Not read yet". */
export function jobFacts(job: JobDetail): Fact[] {
  const missing = (words: string) => (job.posting_read === false ? UNREAD : words);
  const rows: [string, string][] = [
    ["Pay", formatSalary(job.salary_min, job.salary_max, job.salary_currency) || missing("Not stated")],
    ["Experience", formatYears(job.years_min, job.years_max) || missing("Not stated")],
    ["Level", levelText(job)],
    ["Visa", job.sponsorship === "unknown" ? missing("Not stated") : sponsorshipName(job.sponsorship)],
    ["Location", place(job)],
    ["Workplace", job.workplace === "unknown" ? "" : workplaceName(job.workplace)],
    ["Job type", job.job_type === "unknown" ? "" : jobTypeName(job.job_type)],
    ["Citizenship", job.citizenship === "required" ? "U.S. citizenship required" : ""],
    ["Clearance", job.clearance === "required" ? "Required" : job.clearance === "preferred" ? "Preferred" : ""],
    ["Apply by", job.deadline ? formatDay(job.deadline) : ""],
    ["Start", [job.start_date?.trim(), job.start_immediately ? "Start immediately" : ""].filter(Boolean).join(" · ")],
  ];
  return rows.filter(([, value]) => value).map(([label, value]) => ({ label, value }));
}

/** The level, and what else the years asked leave it open to. */
function levelText(job: JobDetail): string {
  if (job.level === "mixed") return "Mixed: the title and the years asked disagree";
  if (job.level === "any") return "Any level";
  const others = (job.levels ?? []).filter((l) => l !== job.level).map((l) => levelName(l).toLowerCase());
  return others.length ? `${levelName(job.level)}, also open to ${others.join(" and ")}` : levelName(job.level);
}
