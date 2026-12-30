// Words and numbers for the page. Everything here is plain text; React escapes it.

import type { Job, Level } from "./api.ts";

export const LEVEL_NAMES: Record<Level, string> = {
  new_grad: "New grad",
  entry: "Entry",
  intern: "Intern",
  mid: "Mid",
  senior: "Senior",
  unconfirmed: "Unconfirmed",
  mixed: "Mixed",
  any: "Any level",
};

const WORKPLACE_NAMES: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site", unknown: "Not stated" };
const SPONSORSHIP_NAMES: Record<string, string> = {
  unknown: "Not stated",
  yes: "Explicitly sponsors visas",
  no: "Explicitly doesn't sponsor visas",
};
const ROW_SPONSORSHIP: Record<string, string> = { yes: "sponsors visas", no: "doesn't sponsor visas" }; // a row has less room
const JOB_TYPE_NAMES: Record<string, string> = {
  full_time: "Full time",
  part_time: "Part time",
  contract: "Contract",
  internship: "Internship",
  temporary: "Temporary",
  unknown: "Not stated",
};
const FAMILY_NAMES: Record<string, string> = {
  software: "Software",
  data_ml: "Data and ML",
  it_security: "IT and security",
  hardware: "Hardware",
  engineering: "Engineering",
  product: "Product",
  design: "Design",
  science_research: "Science and research",
  sales: "Sales",
  marketing: "Marketing",
  customer_support: "Customer support",
  operations: "Operations",
  finance_accounting: "Finance and accounting",
  legal: "Legal",
  people_hr: "People and HR",
  healthcare: "Healthcare",
  education: "Education",
  consulting: "Consulting",
  admin: "Admin",
  trades_manufacturing: "Trades and manufacturing",
  retail_hospitality: "Retail and hospitality",
  media_writing: "Media and writing",
  other: "Other",
};

/** A display name for a value, or the value itself if it is new to this page. */
function named(names: Record<string, string>, value: string | null | undefined): string {
  return value ? (names[value] ?? value.replace(/_/g, " ")) : "";
}

export const workplaceName = (v: string | null | undefined) => named(WORKPLACE_NAMES, v);
export const sponsorshipName = (v: string | null | undefined) => named(SPONSORSHIP_NAMES, v);
export const jobTypeName = (v: string | null | undefined) => named(JOB_TYPE_NAMES, v);
export const familyName = (v: string | null | undefined) => named(FAMILY_NAMES, v);
export const levelName = (v: string | null | undefined) => named(LEVEL_NAMES, v);

/** Required years as "0–1 yrs", "3+ yrs" or "2 yrs"; "" when the posting asks for none. */
export function formatYears(min: number | null, max: number | null): string {
  if (min === null && max === null) return "";
  if (min === null) return `up to ${max} yrs`;
  if (max === null) return min === 0 ? "0 yrs" : `${min}+ yrs`;
  if (max <= min) return `${min} ${min === 1 ? "yr" : "yrs"}`;
  return `${min}–${max} yrs`;
}

/** A yearly amount short: 85000 -> "85k", 85500 -> "85.5k", 1200000 -> "1.2M", 900 -> "900". */
function short(n: number): string {
  const trim = (x: number) => String(Math.round(x * 10) / 10);
  if (n >= 1_000_000) return `${trim(n / 1_000_000)}M`;
  if (n >= 1000) return `${trim(n / 1000)}k`;
  return String(Math.round(n));
}

const SYMBOLS: Record<string, string> = { USD: "$", CAD: "CA$", AUD: "A$", GBP: "£", EUR: "€", INR: "₹" };

/** The posted yearly range: "$80k–100k", "from $80k", "up to €60k"; "" when there is none. */
export function formatSalary(min: number | null, max: number | null, currency: string | null): string {
  if (min === null && max === null) return "";
  const cur = (currency ?? "").toUpperCase();
  const symbol = SYMBOLS[cur];
  const money = (n: number) => (symbol ? `${symbol}${short(n)}` : `${short(n)}${cur ? ` ${cur}` : ""}`);
  if (min !== null && max !== null && max > min) {
    return symbol ? `${symbol}${short(min)}–${short(max)}` : `${short(min)}–${short(max)}${cur ? ` ${cur}` : ""}`;
  }
  if (min !== null && max !== null) return money(min);
  if (min !== null) return `from ${money(min)}`;
  return `up to ${money(max as number)}`;
}

/** How long ago an instant was: "just now", "12 min ago", "3 h ago", "2 d ago", or the date. */
export function ago(instant: string | null, now: Date = new Date()): string {
  if (!instant) return "";
  const then = new Date(instant);
  if (Number.isNaN(then.getTime())) return "";
  const minutes = Math.floor((now.getTime() - then.getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days} d ago`;
  return formatDay(then.toISOString().slice(0, 10));
}

/** A day written YYYY-MM-DD as "Dec 27, 2026" (read and printed as UTC, so it never shifts). */
export function formatDay(day: string | null): string {
  if (!day) return "";
  const date = new Date(`${day.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return day;
  return date.toLocaleDateString("en-US", { timeZone: "UTC", year: "numeric", month: "short", day: "numeric" });
}

/** An instant in New York time, where the board's days are counted: "Dec 27, 3:04 PM ET". */
export function formatTime(instant: string | null): string {
  if (!instant) return "";
  const date = new Date(instant);
  if (Number.isNaN(date.getTime())) return instant;
  const text = date.toLocaleString("en-US", {
    timeZone: "America/New_York",
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
  return `${text} ET`;
}

/** Today's date in New York as YYYY-MM-DD (the board's days are New York days). */
export function todayInNewYork(now: Date = new Date()): string {
  // en-CA prints dates as YYYY-MM-DD.
  return now.toLocaleDateString("en-CA", { timeZone: "America/New_York" });
}

/** Where the job is: its location text, else region and country. */
export function place(job: Pick<Job, "location" | "region" | "country">): string {
  if (job.location?.trim()) return job.location.trim();
  return [job.region, job.country].filter(Boolean).join(", ");
}

/** A job's level for a list row; "" for unconfirmed, since nothing was said. */
function rowLevel(job: Job): string {
  if (job.level === "unconfirmed") return "";
  if (job.level === "mixed") return "mixed signals";
  return levelName(job.level).toLowerCase();
}

/** A list row's facts in three parts: where (place, workplace), what (level · years · visa · salary), and when. */
export function rowFacts(job: Job, now: Date = new Date()): { where: string; workplace: string; terms: string; when: string } {
  return {
    where: place(job),
    workplace: job.workplace === "unknown" ? "" : workplaceName(job.workplace),
    terms: [
      rowLevel(job),
      formatYears(job.years_min, job.years_max),
      ROW_SPONSORSHIP[job.sponsorship] ?? "",
      formatSalary(job.salary_min, job.salary_max, job.salary_currency),
    ]
      .filter(Boolean)
      .join(" · "),
    when: job.dropped_at ? ago(job.dropped_at, now) : "",
  };
}

/** The address if it is an ordinary web link (http or https), else null; postings can hold anything. */
export function safeLink(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : null;
  } catch {
    return null;
  }
}

/** A count for a filter option: "1,204", or "" when unknown. */
export function formatCount(n: number | undefined): string {
  return n === undefined ? "" : n.toLocaleString("en-US");
}

/** "1,204 jobs" / "1 job" / "10,000+ jobs" for the result count (the server stops counting at 10,000). */
export function jobsCount(n: number): string {
  if (n >= 10_000) return "10,000+ jobs";
  return n === 1 ? "1 job" : `${n.toLocaleString("en-US")} jobs`;
}
