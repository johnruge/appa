// The board: a title search, how it was read, the filters, and a page of jobs, newest first.
import { type FormEvent, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { jobAddress, rememberBoard } from "./address.ts";
import type { Job, Reading } from "./api.ts";
import { FilterPanel } from "./FilterPanel.tsx";
import { addressQuery, type Filters, MAX_PAGE, MAX_QUERY, readFilters } from "./filters.ts";
import { jobsCount, LEVEL_NAMES, rowFacts, safeLink } from "./format.ts";
import { go, Link, OutLink } from "./navigation.tsx";
import { Pager, pageCount } from "./Pager.tsx";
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
  const [board, again] = useBoard(filters);
  const facets = useFacets(filters);
  const places = usePlaces();
  const now = useNow();
  const list = useRef<HTMLDivElement>(null);
  const turned = useRef(false); // a page link was used, and the list hasn't been shown from its top yet
  const latest = useRef(filters);
  latest.current = filters;
  useTitle(filters.q.trim());

  // Back, Forward and links change the search, and the box must follow.
  if (filters.q !== searchedFor) {
    setSearchedFor(filters.q);
    setText(filters.q);
  }

  // The search runs once the person stops typing. Typing replaces the address instead of adding to history.
  useEffect(() => {
    if (text === latest.current.q) return;
    const timer = setTimeout(() => {
      go(boardAddress({ ...latest.current, q: text, levelWords: true, page: 1 }), { replace: true, keepScroll: true });
    }, TYPING_PAUSE);
    return () => clearTimeout(timer);
  }, [text]);

  // Coming back from a job puts the list where it was.
  useLayoutEffect(() => {
    if (board.scrollY > 0 && board.jobs.length > 0) window.scrollTo(0, board.scrollY);
  }, []); // only when the page is first drawn

  // Turning a page starts at the top of the list, for the eyes and for a screen reader.
  useLayoutEffect(() => {
    if (!turned.current) return;
    list.current?.scrollIntoView();
    if (board.loading) return;
    turned.current = false;
    list.current?.focus({ preventScroll: true });
  }, [filters.page, board.loading]);

  /** Show the board with other filters, from page 1 (a new history step, so Back undoes it). */
  function set(next: Filters) {
    go(boardAddress({ ...next, q: text, page: 1 }), { keepScroll: true });
  }

  /** Run the search now, without waiting for the pause. */
  function submit(e: FormEvent) {
    e.preventDefault();
    go(boardAddress({ ...filters, q: text, levelWords: text === filters.q ? filters.levelWords : true, page: 1 }), {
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

      <div ref={list} className="list" tabIndex={-1}>
        <Results board={board} now={now} remember={remember} again={again} page={filters.page}
          address={(page) => boardAddress({ ...filters, page })} onTurn={() => { turned.current = true; }} />
      </div>
    </>
  );
}

type ResultsProps = {
  board: Board;
  now: Date;
  remember: () => void;
  again: () => void;
  page: number;
  address: (page: number) => string; // the address of another page of this view
  onTurn: () => void; // a page link was used
};

/** One page of the list: a status line, the jobs, and links to the other pages. */
export function Results({ board, now, remember, again, page, address, onTurn }: ResultsProps) {
  const last = pageCount(board.total ?? 0);
  const past = !board.loading && !board.problem && board.jobs.length === 0 && page > 1; // an old or made-up address
  return (
    <section className="results" aria-label="Jobs" aria-busy={board.loading}>
      <p role="status" className={board.problem ? "problem" : board.loading ? "working" : "small"}>
        {board.problem || (board.loading ? "Loading jobs…" : past ? `There is no page ${page}.` : statusLine(board.total, page, last))}
      </p>
      {board.problem && <p><button type="button" onClick={again}>Try again</button></p>}
      {past && <p><Link href={address(1)} keepScroll onClick={onTurn}>Go to page 1</Link></p>}
      {board.jobs.length > 0 && (
        <ol className="jobs">
          {board.jobs.map((job) => <li key={job.id}><JobRow job={job} now={now} remember={remember} /></li>)}
        </ol>
      )}
      {board.jobs.length > 0 && <Pager page={page} last={last} address={address} onTurn={onTurn} />}
      {board.jobs.length > 0 && page === MAX_PAGE && (
        <p className="small">Pages stop at {MAX_PAGE}. Add a filter or a search to see older jobs.</p>
      )}
    </section>
  );
}

/** What the list holds, for the status line. */
function statusLine(total: number | null, page: number, last: number): string {
  if (total === null) return "";
  if (total === 0) return "No jobs match. Try fewer filters or another search.";
  return `${jobsCount(total)}, newest first${last > 1 ? ` · page ${page} of ${last}` : ""}`;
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
