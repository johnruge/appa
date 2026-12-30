// Every call uses a relative address (/api/...). The page never learns where the API server
// really is; Caddy (or Vite, in development) knows.

import type { Place } from "./places.ts";
import type { Mine } from "./resume.ts";

// "any": a years range from 0 to senior ("0-10 years"); such a job shows under every level in `levels`.
export type Level = "new_grad" | "entry" | "intern" | "mid" | "senior" | "unconfirmed" | "mixed" | "any";

// A job as the list shows it: facts only. Every text field comes from a posting, so it is
// shown as text and never as HTML.
export type Job = {
  id: number;
  company: string;
  title: string;
  location: string | null;
  url: string;
  ats: string | null;
  level: Level;
  levels?: Level[]; // every level the job is open to
  years_min: number | null;
  years_max: number | null;
  sponsorship: "yes" | "no" | "unknown";
  citizenship: "required" | "not_mentioned";
  clearance: "required" | "preferred" | "not_mentioned";
  workplace: "remote" | "hybrid" | "onsite" | "unknown";
  country: string | null;
  region: string | null;
  places?: string[];
  job_type: string;
  family: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  deadline: string | null;
  start_date: string | null;
  start_immediately: boolean | null;
  posted_at: string | null;
  first_seen_at: string | null;
  dropped_at: string | null;
  closed_at: string | null;
  repost_of: number | null;
  reposted: boolean;
  closed: boolean;
  close_match?: boolean;
  copies?: number; // and how many other places the same posting is in
};

/** duties and asks are the posting's main points, short quotes; empty when it has no clear ones. posting_read is false
for a job that closed before appa read more than its title and its source's labels. The API also sends each tag's
evidence and the sources. */
export type JobDetail = Job & { posting_read?: boolean; duties?: string[]; asks?: string[]; more_points?: number };

// How the server read the title query ("how we read your search").
export type Reading = {
  q: string;
  words: string[];
  levels: Level[];
  level_words: string[];
  aliases: [string, string][];
  corrections: Record<string, string[]>;
  related: string[];
  fuzzy: boolean;
  summary: string;
};

export type JobsPage = { jobs: Job[]; next_cursor: string | null; reading: Reading; total_estimate: number };
export type Facets = Record<"level" | "family" | "sponsorship" | "workplace" | "job_type", Record<string, number>>;
export type Stats = { jobs_live: number; new_today: number; sources_read_last_day: number; last_read_at: string | null };

export class ApiError extends Error {
  code: string;
  status: number; // 0 if there was no reply at all
  retryAfter: number; // seconds, 0 if not told
  constructor(code: string, message: string, status = 0, retryAfter = 0) {
    super(message);
    this.code = code;
    this.status = status;
    this.retryAfter = retryAfter;
  }
}

/** Fetch one API address as JSON; any failure becomes an ApiError with a sentence to show. With a body it is a POST. */
async function get<T>(path: string, signal?: AbortSignal, body?: unknown): Promise<T> {
  let res: Response;
  try {
    const send = body === undefined ? {} : { method: "POST", body: JSON.stringify(body) };
    const headers = { Accept: "application/json", ...(body !== undefined && { "Content-Type": "application/json" }) };
    res = await fetch(path, { signal, headers, ...send });
  } catch {
    if (signal?.aborted) throw new ApiError("cancelled", "Cancelled.");
    throw new ApiError("offline", "Can't reach the job board. Check your connection and try again.");
  }
  if (!res.ok) {
    const reply = await res.json().catch(() => null);
    const problem = reply?.error;
    const retryAfter = Number(res.headers.get("Retry-After")) || 0;
    if (res.status === 429) {
      const wait = retryAfter ? ` Try again in ${retryAfter} s.` : " Try again in a minute.";
      throw new ApiError("rate_limited", `Too many requests from your network.${wait}`, 429, retryAfter);
    }
    throw new ApiError(
      typeof problem?.code === "string" ? problem.code : "unavailable",
      typeof problem?.message === "string" ? problem.message : "Something went wrong on our side. Try again.",
      res.status,
      retryAfter,
    );
  }
  try {
    return readJson(await res.text()) as T;
  } catch {
    throw signal?.aborted
      ? new ApiError("cancelled", "Cancelled.")
      : new ApiError("unavailable", "The answer was cut off. Try again.");
  }
}

// Characters a posting can use to hide text or flip the order of what follows it on screen (bidi
// overrides and isolates, direction marks, zero-width space, word joiner, byte-order mark) and
// control characters other than tab and newline. Zero-width joiners stay: emoji and some scripts need them.
const HIDDEN = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F\u061C\u200B\u200E\u200F\u202A-\u202E\u2060\u2066-\u2069\uFEFF]/g;

/** Text from a posting without characters that hide text or reorder the page around it. */
export function plainText(text: string): string {
  return text.replace(HIDDEN, "");
}

/** Parse a reply's JSON, cleaning every string in it with plainText. */
export function readJson(text: string): unknown {
  return JSON.parse(text, (_key, value) => (typeof value === "string" ? plainText(value) : value));
}

export const api = {
  jobs: (params: URLSearchParams, signal?: AbortSignal) => get<JobsPage>(withQuery("/api/jobs", params), signal),
  match: (params: URLSearchParams, mine: Mine, signal?: AbortSignal) => patiently(() => get<JobsPage>(withQuery("/api/match", params), signal, mine), signal),
  facets: (params: URLSearchParams, signal?: AbortSignal) => get<Facets>(withQuery("/api/facets", params), signal),
  places: (signal?: AbortSignal) => get<{ places: Place[] }>("/api/places", signal),
  job: (id: number, signal?: AbortSignal) => get<JobDetail>(`/api/jobs/${id}`, signal),
  stats: (signal?: AbortSignal) => get<Stats>("/api/stats", signal),
};

const TRIES = 15; // with at most 5 seconds between them: a server that has just started is ready within a minute

/** Ask, and ask again by itself while the server says it is starting or busy and when to come back. */
export async function patiently<T>(ask: () => Promise<T>, signal?: AbortSignal): Promise<T> {
  for (let left = TRIES; ; left--) {
    try {
      return await ask();
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 503 || !e.retryAfter || left <= 1 || signal?.aborted) throw e;
      await new Promise((go) => setTimeout(go, Math.min(e.retryAfter, 5) * 1000));
    }
  }
}

/** The path with its query string, or the bare path when there are no parameters. */
function withQuery(path: string, params: URLSearchParams): string {
  const text = params.toString();
  return text ? `${path}?${text}` : path;
}
