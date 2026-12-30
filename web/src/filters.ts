// The filters live in the address, so a view can be shared or bookmarked. The address uses the
// API's own parameter names. Anything in an address can be wrong or made up, so every value is
// checked here and unknown ones are dropped.

import type { Level } from "./api.ts";
import { MAX_PLACES, PLACE } from "./places.ts";

export const LEVELS: Level[] = ["new_grad", "entry", "intern", "mid", "senior", "unconfirmed", "mixed"];
export const DEFAULT_LEVELS: Level[] = ["new_grad", "entry"];
export const SPONSORSHIP = ["unknown", "yes", "no"]; // "not stated" first: most postings don't say
export const WORKPLACE = ["remote", "hybrid", "onsite", "unknown"];
export const JOB_TYPES = ["full_time", "part_time", "contract", "internship", "temporary", "unknown"];
export const FAMILIES = [
  "software", "data_ml", "it_security", "hardware", "engineering", "product", "design", "science_research",
  "sales", "marketing", "customer_support", "operations", "finance_accounting", "legal", "people_hr",
  "healthcare", "education", "consulting", "admin", "trades_manufacturing", "retail_hospitality",
  "media_writing", "other",
];
// "week" and "month": this week (from Monday) or month so far, in New York; "all": any time
export const WINDOWS = ["1d", "3d", "7d", "30d", "90d", "week", "month", "all"];
export const DEFAULT_WINDOW = "90d";
export const MAX_QUERY = 200; // the server cuts longer queries here
export const PAGE_SIZE = 50; // jobs on a page: what the server sends when no limit is asked for
export const MAX_PAGE = 200; // the server numbers pages up to here
export const MAX_SALARY = 10_000_000;
const MAX_DEADLINE_DAYS = 366;

export type Filters = {
  q: string;
  levels: Level[]; // empty means every level
  levelWords: boolean; // false once the person removed the level their search words asked for
  window: string; // one of WINDOWS, a month "2026-11", a day "2026-12-27", or days "2026-12-01..2026-12-27"
  sponsorship: string[];
  citizenship: "" | "required" | "not_mentioned"; // "" is either
  clearance: "" | "required" | "not_mentioned";
  workplace: string[];
  jobType: string[];
  family: string[];
  salaryMin: number | null;
  deadlineWithin: number | null;
  hideReposts: boolean;
  place: string[]; // "US-NY/New York", "US-CA", "GB": jobs in any of them (see places.ts)
  country: string; // older addresses: a country, or (region) a U.S. state; kept if an address has them
  region: string;
  page: number; // from 1; any change of filter goes back to 1
};

export const DEFAULTS: Filters = {
  q: "",
  levels: DEFAULT_LEVELS,
  levelWords: true,
  window: DEFAULT_WINDOW,
  sponsorship: [],
  citizenship: "",
  clearance: "",
  workplace: [],
  jobType: [],
  family: [],
  salaryMin: null,
  deadlineWithin: null,
  hideReposts: false,
  place: [],
  country: "",
  region: "",
  page: 1,
};

/** The allowed values in a comma list, in the allowed order, without repeats. */
function pick<T extends string>(text: string | null, allowed: readonly T[]): T[] {
  const given = new Set((text ?? "").toLowerCase().split(",").map((s) => s.trim()));
  return allowed.filter((value) => given.has(value));
}

/** A whole number between low and high, or null. */
function wholeNumber(text: string | null, low: number, high: number): number | null {
  if (text === null || !/^\d{1,9}$/.test(text.trim())) return null;
  const n = Number(text.trim());
  return n >= low && n <= high ? n : null;
}

/** True if text is a real calendar day written YYYY-MM-DD (from 2000 on). */
export function isDay(text: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
  const date = new Date(`${text}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === text && date.getUTCFullYear() >= 2000;
}

/** True if text is a range of real days written YYYY-MM-DD..YYYY-MM-DD, running forward. */
export function isRange(text: string): boolean {
  const [a, b, ...rest] = text.split("..");
  return rest.length === 0 && !!a && !!b && isDay(a) && isDay(b) && a <= b;
}

/** True if text is a real month written YYYY-MM (from 2000 on). */
export function isMonth(text: string): boolean {
  return /^\d{4}-\d{2}$/.test(text) && isDay(`${text}-01`);
}

/** One allowed value, or "". */
function oneOf<T extends string>(text: string | null, allowed: readonly T[]): T | "" {
  const t = (text ?? "").trim().toLowerCase();
  return (allowed as readonly string[]).includes(t) ? (t as T) : "";
}

/** True when neither U.S. citizenship nor a clearance is asked for ("Open to all"). */
export function openToAll(f: Filters): boolean {
  return f.citizenship === "not_mentioned" && f.clearance === "not_mentioned";
}

/** A two-letter code in capitals, or "". */
function code(text: string | null): string {
  const t = (text ?? "").trim().toUpperCase();
  return /^[A-Z]{2}$/.test(t) ? t : "";
}

/** The places in an address's comma list that are written the way the server writes them, at most
 * MAX_PLACES, without repeats. */
function placeList(text: string | null): string[] {
  const out: string[] = [];
  for (const item of (text ?? "").split(",")) {
    const p = item.trim().replace(/\s+/g, " ");
    if (PLACE.test(p) && !out.includes(p) && out.length < MAX_PLACES) out.push(p);
  }
  return out;
}

/** A yes/no address value, the way the API reads it. */
function flag(text: string | null, otherwise: boolean): boolean {
  const t = (text ?? "").trim().toLowerCase();
  if (["1", "true", "yes", "on"].includes(t)) return true;
  if (["0", "false", "no", "off"].includes(t)) return false;
  return otherwise;
}

/** The filters an address's query string asks for; anything unknown or bad falls back to the default. */
export function readFilters(search: string): Filters {
  const p = new URLSearchParams(search);
  const level = p.get("level");
  const window = (p.get("window") ?? "").trim().toLowerCase();
  return {
    q: (p.get("q") ?? "").slice(0, MAX_QUERY),
    levels: level === null ? DEFAULT_LEVELS : level === "all" ? [] : orDefault(pick(level, LEVELS)),
    levelWords: flag(p.get("level_words"), true),
    window: WINDOWS.includes(window) || isDay(window) || isMonth(window) || isRange(window) ? window : DEFAULT_WINDOW,
    sponsorship: pick(p.get("sponsorship"), SPONSORSHIP),
    citizenship: oneOf(p.get("citizenship"), ["required", "not_mentioned"] as const),
    clearance: oneOf(p.get("clearance"), ["required", "not_mentioned"] as const),
    workplace: pick(p.get("workplace"), WORKPLACE),
    jobType: pick(p.get("job_type"), JOB_TYPES),
    family: pick(p.get("family"), FAMILIES),
    salaryMin: wholeNumber(p.get("salary_min"), 0, MAX_SALARY),
    deadlineWithin: wholeNumber(p.get("deadline_within"), 0, MAX_DEADLINE_DAYS),
    hideReposts: flag(p.get("hide_reposts"), false),
    place: placeList(p.get("place")),
    country: code(p.get("country")),
    region: code(p.get("region")),
    page: wholeNumber(p.get("page"), 1, MAX_PAGE) ?? 1,
  };
}

/** A level list from an address that named only unknown levels means the default. */
function orDefault(levels: Level[]): Level[] {
  return levels.length > 0 ? levels : DEFAULT_LEVELS;
}

/** True if two level lists hold the same levels. */
function sameLevels(a: Level[], b: Level[]): boolean {
  return a.length === b.length && a.every((level) => b.includes(level));
}

/** The parameters every filter sends to the API (also the address's, minus its defaults). */
function common(f: Filters): [string, string][] {
  const out: [string, string][] = [];
  const add = (name: string, value: string) => value && out.push([name, value]);
  add("q", f.q.trim() ? f.q : "");
  add("window", f.window);
  add("sponsorship", f.sponsorship.join(","));
  add("citizenship", f.citizenship);
  add("clearance", f.clearance);
  add("workplace", f.workplace.join(","));
  add("job_type", f.jobType.join(","));
  add("family", f.family.join(","));
  add("salary_min", f.salaryMin === null ? "" : String(f.salaryMin));
  add("deadline_within", f.deadlineWithin === null ? "" : String(f.deadlineWithin));
  add("hide_reposts", f.hideReposts ? "1" : "");
  add("level_words", f.levelWords ? "" : "0");
  add("place", f.place.join(","));
  add("country", f.country);
  add("region", f.region);
  add("page", f.page > 1 ? String(f.page) : "");
  return out;
}

/** The query string for the page's address, leaving out defaults ("" when everything is default). */
export function addressQuery(f: Filters): string {
  const p = new URLSearchParams();
  if (f.q.trim()) p.set("q", f.q);
  if (!sameLevels(f.levels, DEFAULT_LEVELS)) p.set("level", f.levels.length ? orderLevels(f.levels).join(",") : "all");
  for (const [name, value] of common(f)) if (name !== "q" && !(name === "window" && value === DEFAULT_WINDOW)) p.set(name, value);
  const text = p.toString();
  return text ? `?${text}` : "";
}

/** The parameters for /api/jobs, and without page for /api/facets (no level parameter means every level). */
export function apiParams(f: Filters): URLSearchParams {
  const p = new URLSearchParams();
  for (const [name, value] of common(f)) p.set(name, name === "q" ? value.slice(0, MAX_QUERY) : value);
  if (f.levels.length > 0) p.set("level", orderLevels(f.levels).join(","));
  return p;
}

/** Levels in the board's fixed order. */
function orderLevels(levels: Level[]): Level[] {
  return LEVELS.filter((level) => levels.includes(level));
}

/** The list with value added, or taken out if it was there. */
export function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

/** True if a filter other than the title search differs from the default (so "Reset" is worth showing). */
export function changed(f: Filters): boolean {
  return addressQuery({ ...f, q: "", page: 1 }) !== "";
}
