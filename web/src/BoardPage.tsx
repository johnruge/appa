// The board: a title search, how it was read, the filters, and the jobs, newest first.
import { type FormEvent, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { jobAddress, rememberBoard } from "./address.ts";
import type { Job, Reading } from "./api.ts";
import { FilterPanel } from "./FilterPanel.tsx";
import { addressQuery, type Filters, MAX_QUERY, readFilters } from "./filters.ts";
import { jobsCount, LEVEL_NAMES, rowFacts, safeLink } from "./format.ts";
import { go, Link, OutLink } from "./navigation.tsx";
import { Badges, Chip, Freshness, useTitle } from "./parts.tsx";
import { readingLine } from "./reading.ts";
import { type Board, keepScroll, useBoard, useFacets, usePlaces } from "./useBoard.ts";

const TYPING_PAUSE = 300; // ms after the last key before the search runs

/** The address for a view of the board. */
function boardAddress(f: Filters): string {
  return `/${addressQuery(f)}`;
}

/** The board page; its filters come from the address. */
export function BoardPage({ search }: { search: string }) {
  const filters = useMemo(() => readFilters(search), [search]);
  const [text, setText] = useState(filters.q);
  const [searchedFor, setSearchedFor] = useState(filters.q);
  const [board, more, again] = useBoard(filters);
  const facets = useFacets(filters);
  const places = usePlaces();
  const now = useNow();
  const sentinel = useRef<HTMLDivElement>(null);
  const latest = useRef({ filters, more });
  latest.current = { filters, more };
  useTitle(filters.q.trim());

  // Back, Forward and links change the search, and the box must follow.
  if (filters.q !== searchedFor) {
    setSearchedFor(filters.q);
    setText(filters.q);
  }

  // The search runs once the person stops typing. Typing replaces the address instead of adding to history.
  useEffect(() => {
    if (text === latest.current.filters.q) return;
    const timer = setTimeout(() => {
      go(boardAddress({ ...latest.current.filters, q: text, levelWords: true }), { replace: true, keepScroll: true });
    }, TYPING_PAUSE);
    return () => clearTimeout(timer);
  }, [text]);

  // Coming back from a job puts the list where it was.
  useLayoutEffect(() => {
    if (board.scrollY > 0 && board.jobs.length > 0) window.scrollTo(0, board.scrollY);
  }, []); // only when the page is first drawn

  // The next page loads when the end of the list comes near.
  useEffect(() => {
    const end = sentinel.current;
    if (!end || !board.cursor || board.problem || typeof IntersectionObserver === "undefined") return;
    const watch = new IntersectionObserver((seen) => {
      if (seen.some((e) => e.isIntersecting)) latest.current.more();
    }, { rootMargin: "800px 0px" });
    watch.observe(end);
    return () => watch.disconnect();
  }, [board.cursor, board.problem]);

  /** Show the board with other filters (a new history step, so Back undoes it). */
  function set(next: Filters) {
    go(boardAddress({ ...next, q: text }), { keepScroll: true });
  }

  /** Run the search now, without waiting for the pause. */
  function submit(e: FormEvent) {
    e.preventDefault();
    go(boardAddress({ ...filters, q: text, levelWords: text === filters.q ? filters.levelWords : true }), {
      replace: true,
      keepScroll: true,
    });
  }

  const remember = () => {
    keepScroll(filters, window.scrollY);
    rememberBoard(location.pathname + location.search);
  };
  return (
    <>
      <header className="intro">
        <h1>Find jobs the day they're posted.</h1>
        <p className="small">
          <Freshness after=" · " /><Link href="/agents">Connect your agent →</Link>
        </p>
      </header>
      <form role="search" action="/" method="get" onSubmit={submit}>
        <label className="unseen" htmlFor="q">Search job titles</label>
        <input
          id="q"
          name="q"
          className="q"
          type="search"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="software engineer, nurse, analyst…"
          maxLength={MAX_QUERY}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          enterKeyHint="search"
        />
        <ReadingLine reading={board.reading} filters={filters} set={set} />
      </form>

      <FilterPanel filters={filters} facets={facets} places={places} set={set} />

      <Results board={board} now={now} remember={remember} more={more} again={again} />
      <div ref={sentinel} />
    </>
  );
}

type ResultsProps = { board: Board; now: Date; remember: () => void; more: () => void; again: () => void };

/** The list: a status line, the jobs, and at its end "Show more", a paging problem, or "End of the list". */
export function Results({ board, now, remember, more, again }: ResultsProps) {
  const first = board.loading && board.jobs.length === 0;
  // A next page that fails is told at the end of the list, where the person is when it happens.
  const firstProblem = board.jobs.length === 0 ? board.problem : "";
  return (
    <section className="results" aria-label="Jobs" aria-busy={board.loading}>
      <p role="status" className={firstProblem ? "problem" : first ? "working" : "small"}>
        {firstProblem || (first ? "Loading jobs…" : statusLine(board.total, board.jobs.length))}
      </p>
      {firstProblem && <p><button type="button" onClick={again}>Try again</button></p>}
      {board.jobs.length > 0 && (
        <ol>
          {board.jobs.map((job) => <li key={job.id}><JobRow job={job} now={now} remember={remember} /></li>)}
        </ol>
      )}
      {board.problem && board.jobs.length > 0 && (
        <p className="more" role="alert">
          <span className="problem">{board.problem}</span>{" "}
          <button type="button" onClick={more}>Try again</button>
        </p>
      )}
      {board.cursor && !board.problem && (
        <p className="more">
          <button type="button" onClick={more} disabled={board.loading}>{board.loading ? "Loading…" : "Show more"}</button>
        </p>
      )}
      {!board.cursor && !board.loading && board.jobs.length > 0 && <p className="small">End of the list.</p>}
    </section>
  );
}

/** What the list holds, for the status line. */
function statusLine(total: number | null, shown: number): string {
  if (total === null) return "";
  if (total === 0 && shown === 0) return "No jobs match. Try fewer filters or another search.";
  return `${jobsCount(total)}, newest first`;
}

/** One job in the list: the job, where it is, when it went up, and Apply on the right. The title and Apply both go to the
employer's own page; Details, after what the job asks and pays, opens the job here. A closed job has no Apply. */
function JobRow({ job, now, remember }: { job: Job; now: Date; remember: () => void }) {
  const link = safeLink(job.url);
  const facts = rowFacts(job, now);
  return (
    <article className="row">
      <div className="what">
        <h2>
          {link
            ? <OutLink href={link} label={`${job.title} at ${job.company}, on the employer's site (opens a new tab)`}>{job.title}</OutLink>
            : job.title}
          <Badges reposted={job.reposted} closed={job.closed} closeMatch={job.close_match} />
        </h2>
        <p>
          {job.company}
          <span className="terms-line">{facts.terms && ` · ${facts.terms}`}{" · "}</span>
          <Link href={jobAddress(job.id)} onClick={remember} aria-label={`Details: ${job.title} at ${job.company}`}>Details</Link>
        </p>
      </div>
      <div className="where small">
        {facts.where && <p className="place" title={facts.where}>{facts.where}</p>}
        {facts.workplace && <p>{facts.workplace}</p>}
      </div>
      <div className="when small">
        {facts.when && <p>{facts.when}</p>}
      </div>
      {link && !job.closed && (
        <OutLink href={link} className="apply-button" label={`Apply: ${job.title} at ${job.company}, on the employer's site (opens a new tab)`}>Apply</OutLink>
      )}
    </article>
  );
}

type ReadingProps = { reading: Reading | null; filters: Filters; set: (next: Filters) => void };

// Not announced to screen readers, because it changes while the person types.
function ReadingLine({ reading, filters, set }: ReadingProps) {
  const line = filters.q.trim() ? readingLine(reading) : null;
  if (!line) {
    if (filters.q.trim() && !filters.levelWords) return <LevelWordsAgain filters={filters} set={set} />;
    return null;
  }
  const parts = [
    line.showing ? `showing ${line.showing}` : line.title && `title: ${line.title}`,
    line.also.length > 0 && `also searching ${line.also.join(", ")}`,
    line.close && "close matches included",
  ].filter(Boolean);

  return (
    <p className="reading small">
      How we read your search: {parts.join(" · ")}
      {line.levels.map((level) => (
        <Chip key={level} on onClick={() => set({ ...filters, levelWords: false })}
          label={`Stop reading your words as the level ${LEVEL_NAMES[level]}`}>
          {`+ ${LEVEL_NAMES[level]} ×`}
        </Chip>
      ))}
      {!filters.levelWords && <> <LevelWordsAgain filters={filters} set={set} /></>}
    </p>
  );
}

/** Turn level words back on after they were removed. */
function LevelWordsAgain({ filters, set }: { filters: Filters; set: (next: Filters) => void }) {
  return (
    <button type="button" className="small" onClick={() => set({ ...filters, levelWords: true })}>
      Read level words again
    </button>
  );
}

/** The time now, updated each minute so "3 min ago" stays right. */
function useNow(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 60_000);
    return () => clearInterval(timer);
  }, []);
  return now;
}
