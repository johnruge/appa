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

  const back = <p className="back"><Link href={lastBoard()} className="boxed">← All jobs</Link></p>;
  if (problem) {
    return (
      <>
        {back}
        <h1>{problem}</h1>
        {id !== null && problem !== "There is no such job." && (
          <p><button type="button" className="boxed" onClick={() => setAttempt((n) => n + 1)}>Try again</button></p>
        )}
      </>
    );
  }
  if (!job) return <>{back}<p role="status" className="working">Opening the job…</p></>;

  return <>{back}<Posting job={job} /></>;
}

/** The job itself, framed like the list it came from: who and what with Apply on the right, the facts, the main points,
and Apply again after them. */
export function Posting({ job }: { job: JobDetail }) {
  const link = job.closed ? null : safeLink(job.url);
  const { duties = [], asks = [], more_points: more = 0 } = job;
  const points = duties.length + asks.length > 0;
  const when = job.dropped_at ?? job.posted_at;
  const apply = link && (
    <OutLink href={link} className="apply-button" label={`Apply on ${job.company}'s own site (opens a new tab)`}>Apply</OutLink>
  );
  const note = job.closed ? "The employer has taken this job down, so it is kept here only as a record."
    : !link ? "This job has no usable link."
    : job.posting_read === false ? "appa hasn't read this posting yet, so the level is a guess from the title." : "";

  return (
    <article className="posting">
      <header>
        <div>
          <h1>
            {job.title}
            <Badges reposted={job.reposted} closed={job.closed} />
          </h1>
          <p className="who">
            {job.company}
            {when && <span className="terms-line">{` · dropped ${dayOnly(when) ? formatDay(when.slice(0, 10)) : ago(when)}`}</span>}
          </p>
        </div>
        {apply}
      </header>

      <dl className="glance" aria-label="At a glance">
        {jobFacts(job).map((fact) => (
          <div key={fact.label}>
            <dt>{fact.label}</dt>
            <dd>{fact.value}</dd>
          </div>
        ))}
      </dl>

      {(note || points) && (
        <div className="points">
          {note && <p className="small">{note}</p>}
          <Points title="What you'd do" points={duties} />
          <Points title="What they ask for" points={asks} />
        </div>
      )}
      {apply && points && (
        <div className="end">
          <span className="small">{more > 0 ? `${more} more ${more === 1 ? "point" : "points"} in the full posting on ${host(link)}` : `Opens ${host(link)}`}</span>
          {apply}
        </div>
      )}
    </article>
  );
}

/** One section of the posting's main points, in its own words. */
function Points({ title, points }: { title: string; points: string[] }) {
  if (points.length === 0) return null;
  return (
    <section>
      <h2>{title}</h2>
      <ul>{points.map((p, i) => <li key={i}>{p}</li>)}</ul>
    </section>
  );
}

/** True for a time that stands for a whole day: boards give a posted day, which is kept at noon UTC. */
export function dayOnly(instant: string): boolean {
  const t = new Date(instant);
  return t.getUTCHours() === 12 && t.getUTCMinutes() === 0 && t.getUTCSeconds() === 0 && t.getUTCMilliseconds() === 0;
}

/** The site a link goes to ("boards.greenhouse.io"), so people know before they click. */
function host(link: string): string {
  try {
    return new URL(link).host;
  } catch {
    return "the employer's site";
  }
}
