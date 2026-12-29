// One job: every fact with the words it was read from, the dates, and the apply link.
import { useEffect, useState } from "react";
import { type ApiError, api, type Evidence, type JobDetail } from "./api.ts";
import { lastBoard } from "./address.ts";
import { jobFacts } from "./facts.ts";
import { ago, formatDay, formatTime, safeLink } from "./format.ts";
import { Link, OutLink } from "./navigation.tsx";
import { Badges, Quote, useTitle } from "./parts.tsx";

/** The job page for one id (null when the address isn't a job id). */
export function JobPage({ id }: { id: number | null }) {
  const [job, setJob] = useState<JobDetail | null>(null);
  const [problem, setProblem] = useState(id === null ? "That isn't a job address." : "");
  const [attempt, setAttempt] = useState(0);
  useTitle(job ? `${job.title}, ${job.company}` : "Job");

  useEffect(() => {
    if (id === null) return;
    const stop = new AbortController();
    setProblem("");
    api.job(id, stop.signal).then(setJob, (e: ApiError) => {
      if (e.code !== "cancelled") setProblem(e.status === 404 ? "There is no such job." : e.message);
    });
    return () => stop.abort();
  }, [id, attempt]);

  const back = <p><Link href={lastBoard()}>← All jobs</Link></p>;
  if (problem) {
    return (
      <>
        {back}
        <h1>{problem}</h1>
        {id !== null && problem !== "There is no such job." && (
          <p><button type="button" onClick={() => setAttempt((n) => n + 1)}>Try again</button></p>
        )}
      </>
    );
  }
  if (!job) return <>{back}<p role="status" className="working">Opening the job…</p></>;

  const link = safeLink(job.url);
  const { facts, other } = jobFacts(job);

  return (
    <>
      {back}
      <h1>
        {job.title}
        <Badges reposted={job.reposted} closed={job.closed} />
      </h1>
      <p>{job.company}</p>
      <p className="apply">
        {link
          ? <OutLink href={link} label={`Apply on ${job.company}'s own page (opens a new tab)`}>{`Apply on the employer's page${host(link)}`}</OutLink>
          : "This job has no usable link."}
      </p>
      {job.closed && <p className="small">The employer has taken this job down, so it is kept here only as a record.</p>}
      {job.posting_read === false && !job.closed && (
        <p className="small">appa hasn't read this posting yet. What's here comes from its title, so check the level and the rest on the employer's page.</p>
      )}

      <dl className="facts" aria-label="Facts">
        {facts.map((fact) => (
          <div key={fact.label}>
            <dt>{fact.label}</dt>
            <dd>
              {fact.value}
              <Quotes evidence={fact.evidence} value={fact.value} />
            </dd>
          </div>
        ))}
        {other.length > 0 && (
          <div>
            <dt>Also read</dt>
            <dd><Quotes evidence={other} named /></dd>
          </div>
        )}
      </dl>

      <h2>Dates</h2>
      <dl className="facts" aria-label="Dates">
        <DateRow label="Dropped" when={job.dropped_at} empty="The employer gives no date" />
        <DateRow label="Posted" when={job.posted_at} empty="The employer doesn't say" note="per the employer" />
        <DateRow label="First seen" when={job.first_seen_at} empty="Unknown" />
        <DateRow label="Last checked" when={job.last_checked_at} empty="Unknown" />
        {job.closed_at && <DateRow label="Closed" when={job.closed_at} empty="" />}
      </dl>

      {job.sources.length > 0 && (
        <>
          <h2>Seen on</h2>
          <ul className="sources small">
            {job.sources.map((s, i) => (
              <li key={i}>
                {[s.company ? `${s.name} (${s.company})` : s.name, s.first_seen_at && `since ${formatTime(s.first_seen_at)}`]
                  .filter(Boolean).join(" · ")}
              </li>
            ))}
          </ul>
        </>
      )}

    </>
  );
}

/** The words a fact was read from; named adds which tag each one is for. The rule ids stay in the API
(/api/jobs/{id}), for checking the rules, not on the page. */
function Quotes({ evidence, named = false, value }: { evidence: Evidence[]; named?: boolean; value?: unknown }) {
  // Country and state are often read from the same words: show those words once.
  const seen = new Set<string>(typeof value === "string" ? [value] : []); // a quote that only repeats the value says nothing
  const shown = evidence.filter((e) => named || !e.snippet || !seen.has(e.snippet) && !!seen.add(e.snippet));
  if (shown.length === 0) return null;
  return (
    <>
      {shown.map((e) => (
        <div key={`${e.tag} ${e.rule}`}>
          {named && <p className="small">{`${e.tag.replaceAll("_", " ")}: ${e.value.replaceAll("_", " ")}`}</p>}
          {e.snippet && <Quote text={e.snippet} />}
        </div>
      ))}
    </>
  );
}

/** One date row: the time in New York and how long ago, or what an empty date means. */
function DateRow({ label, when, empty, note }: { label: string; when: string | null; empty: string; note?: string }) {
  const since = ago(when);
  const recent = since.endsWith("ago") || since === "just now"; // older ones would repeat the date
  const shown = when && dayOnly(when) ? formatDay(when.slice(0, 10)) : formatTime(when);
  return (
    <div>
      <dt>{label}</dt>
      <dd>{when ? [shown, recent && since, note].filter(Boolean).join(" · ") : empty}</dd>
    </div>
  );
}

/** True for a time that stands for a whole day: boards give a posted day, which is kept at noon UTC. */
export function dayOnly(instant: string): boolean {
  const t = new Date(instant);
  return t.getUTCHours() === 12 && t.getUTCMinutes() === 0 && t.getUTCSeconds() === 0 && t.getUTCMilliseconds() === 0;
}

/** " (boards.greenhouse.io)" for a link, so people see where it goes. */
function host(link: string): string {
  try {
    return ` (${new URL(link).host})`;
  } catch {
    return "";
  }
}
