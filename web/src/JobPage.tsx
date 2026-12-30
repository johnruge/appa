// One job: the facts at a glance, its main points in the posting's own words, and Apply.
import { useEffect, useState } from "react";
import { type ApiError, api, type JobDetail } from "./api.ts";
import { lastBoard } from "./address.ts";
import { jobFacts } from "./facts.ts";
import { ago, formatDay, safeLink } from "./format.ts";
import { Link, OutLink } from "./navigation.tsx";
import { Badges, useTitle } from "./parts.tsx";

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

  return <>{back}<Posting job={job} /></>;
}

/** The job itself. */
export function Posting({ job }: { job: JobDetail }) {
  const link = job.closed ? null : safeLink(job.url);
  const { duties = [], asks = [] } = job;
  const points = duties.length + asks.length > 0;
  const when = job.dropped_at ?? job.posted_at;
  const apply = link && (
    <p className="apply">
      <OutLink href={link} className="apply-button" label={`Apply on ${job.company}'s own site (opens a new tab)`}>Apply</OutLink>
      <span className="small">{`on the employer's site${host(link)}`}</span>
    </p>
  );

  return (
    <article className="posting">
      <h1>
        {job.title}
        <Badges reposted={job.reposted} closed={job.closed} />
      </h1>
      <p className="who">
        {job.company}
        {when && <span className="terms-line">{` · dropped ${dayOnly(when) ? formatDay(when.slice(0, 10)) : ago(when)}`}</span>}
      </p>
      {job.closed && <p className="small">The employer has taken this job down, so it is kept here only as a record.</p>}
      {!link && !job.closed && <p className="small">This job has no usable link.</p>}
      {apply}

      <dl className="glance" aria-label="At a glance">
        {jobFacts(job).map((fact) => (
          <div key={fact.label}>
            <dt>{fact.label}</dt>
            <dd>{fact.value}</dd>
          </div>
        ))}
      </dl>

      <Points title="What you'd do" points={duties} />
      <Points title="What they ask for" points={asks} />
      <p className="small">{note(job, points)}</p>
      {points && apply}
    </article>
  );
}

/** One section of the posting's main points, in its own words. */
function Points({ title, points }: { title: string; points: string[] }) {
  if (points.length === 0) return null;
  return (
    <section className="points">
      <h2>{title}</h2>
      <ul>{points.map((p, i) => <li key={i}>{p}</li>)}</ul>
    </section>
  );
}

/** Where the points come from, or why there are none. */
function note(job: JobDetail, points: boolean): string {
  if (points) return "The main points, quoted from the posting. The full description is on the employer's site.";
  if (job.posting_read === false) {
    return "appa hasn't read this posting yet. What's here comes from its title and listing, so check the level and the rest on the employer's site.";
  }
  return "The full description is on the employer's site.";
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
