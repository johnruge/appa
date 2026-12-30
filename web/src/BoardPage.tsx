// The board: a title search, how it was read, the filters, and a page of jobs, newest first or best match first.
import { type FormEvent, type RefObject, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { jobAddress, rememberBoard } from "./address.ts";
import type { Job, Reading } from "./api.ts";
import { FilterBar } from "./FilterBar.tsx";
import { MatchBar } from "./MatchBar.tsx";
import { keepMine, useMine } from "./mine.ts";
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
  const asked = useMemo(() => readFilters(search), [search]);
  const mine = useMine();
  const filters = useMemo(() => (mine ? asked : { ...asked, match: false }), [asked, mine]); // an address from someone else
  const [text, setText] = useState(filters.q);
  const [searchedFor, setSearchedFor] = useState(filters.q);
  const [board, again] = useBoard(filters, filters.match ? mine : null);
  const facets = useFacets(filters);
  const places = usePlaces();
  const now = useNow();
  const table = useRef<HTMLDivElement>(null);
  const turned = useRef(false); // a page link was used, and the list hasn't been shown from its top yet
  const latest = useRef(filters);
  latest.current = filters;
  const typed = useRef(text);
  typed.current = text;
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
    if (board.jobs.length === 0) return;
    if (board.scroll.page > 0) window.scrollTo(0, board.scroll.page);
    if (table.current) table.current.scrollTop = board.scroll.table;
  }, []); // only when the page is first drawn

  // Other jobs start at the top of the table.
  const shown = useRef(search);
  useLayoutEffect(() => {
    if (shown.current !== search && table.current) table.current.scrollTop = 0;
    shown.current = search;
  }, [search]);

  // Turning a page shows the table from its top, for the eyes and for a screen reader. Where the table scrolls by
  // itself its top is already in view, and the page stays still.
  useLayoutEffect(() => {
    if (!turned.current || !table.current) return;
    if (table.current.getBoundingClientRect().top < 0) table.current.scrollIntoView();
    if (board.loading) return;
    turned.current = false;
    table.current.focus({ preventScroll: true });
  }, [filters.page, board.loading]);

  /** Show the board with other filters, from page 1 (a new history step, so Back undoes it). */
  function set(next: Filters) {
    go(boardAddress({ ...next, q: text, page: 1 }), { keepScroll: true });
  }

  /** Match with this from now on, best first; or with nothing, newest first again. Reading a file takes a moment, so
  this goes by the filters and the search as they are by then. */
  function match(next: typeof mine) {
    keepMine(next);
    go(boardAddress({ ...latest.current, q: typed.current, match: next !== null, page: 1 }), { keepScroll: true });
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
    keepScroll(filters, filters.match ? mine : null, { page: window.scrollY, table: table.current?.scrollTop ?? 0 });
    rememberBoard(location.pathname + location.search);
  };
  return (
    <>
      <header className="intro">
        <h1>New grad and entry-level jobs in the U.S., the day they're posted.</h1>
        <p className="small"><Freshness /></p>
      </header>
      <div className="find">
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
        </form>
        <MatchBar mine={mine} on={filters.match} sort={(on) => set({ ...filters, match: on })} keep={match} />
      </div>
      <ReadingLine reading={board.reading} filters={filters} set={set} />
      <FilterBar filters={filters} facets={facets} places={places} total={board.loading || filters.match ? null : board.total} set={set} />

      <Results table={table} board={board} match={filters.match} now={now} remember={remember} again={again} page={filters.page}
        address={(page) => boardAddress({ ...filters, page })} onTurn={() => { turned.current = true; }} />
    </>
  );
}

type ResultsProps = {
  table?: RefObject<HTMLDivElement | null>;
  board: Board;
  match?: boolean; // best match first
  now: Date;
  remember: () => void;
  again: () => void;
  page: number;
  address: (page: number) => string; // the address of another page of this view
  onTurn: () => void; // a page link was used
};

/** One page of jobs as a table: a heading row that stays in view, the jobs under it, and links to the other pages.
It is a list in the markup, which suits a job better than cells do, so the column names are only for the eyes. */
export function Results({ table, board, match = false, now, remember, again, page, address, onTurn }: ResultsProps) {
  const last = pageCount(board.total ?? 0);
  const past = !board.loading && !board.problem && board.jobs.length === 0 && page > 1; // an old or made-up address
  return (
    <section className="results" aria-label="Jobs" aria-busy={board.loading}>
      <div ref={table} className="table" tabIndex={-1}>
        <div className="heading small">
          <p role="status" className={board.problem ? "problem" : board.loading ? "working" : undefined}>
            {board.problem || (board.loading ? (match ? "Finding your matches…" : "Loading jobs…") : past ? `There is no page ${page}.` : statusLine(board.total, page, last, match))}
          </p>
          {board.jobs.length > 0 && <><span aria-hidden="true">Location</span><span aria-hidden="true" className="when">Dropped</span></>}
        </div>
        {board.problem && <p className="empty"><button type="button" onClick={again}>Try again</button></p>}
        {past && <p className="empty"><Link href={address(1)} keepScroll onClick={onTurn}>Go to page 1</Link></p>}
        {board.jobs.length > 0 && (
          <ol className="jobs">
            {board.jobs.map((job) => <li key={job.id}><JobRow job={job} now={now} remember={remember} /></li>)}
          </ol>
        )}
      </div>
      {board.jobs.length > 0 && <Pager page={page} last={last} address={address} onTurn={onTurn} />}
      {board.jobs.length > 0 && page === MAX_PAGE && (
        <p className="small after">Pages stop at {MAX_PAGE}. Add a filter or a search to see older jobs.</p>
      )}
    </section>
  );
}

/** What the list holds, for the status line. */
function statusLine(total: number | null, page: number, last: number, match: boolean): string {
  if (total === null) return "";
  if (total === 0) return "No jobs match. Try fewer filters or another search.";
  return `${match ? `Your ${total === 1 ? "best match" : `${total} best matches`}` : `${jobsCount(total)}, newest first`}${last > 1 ? ` · page ${page} of ${last}` : ""}`;
}

/** One job in the list: the job, where it is, when it went up, and Apply on the right. The title opens the job here, with its
main points; Apply goes to the employer's own page. A closed job has no Apply. */
function JobRow({ job, now, remember }: { job: Job; now: Date; remember: () => void }) {
  const link = safeLink(job.url);
  const facts = rowFacts(job, now);
  return (
    <article className="row">
      <div className="what">
        <h2>
          <Link href={jobAddress(job.id)} onClick={remember}>{job.title}</Link>
          <Badges reposted={job.reposted} closed={job.closed} closeMatch={job.close_match} />
        </h2>
        <p>
          {job.company}
          {facts.terms && <span className="terms-line">{` · ${facts.terms}`}</span>}
        </p>
      </div>
      <div className="where small">
        {facts.where && <p className="place" title={facts.where}>{facts.where}</p>}
        {!!job.copies && <p>{`and ${job.copies} more ${job.copies === 1 ? "opening" : "openings"}`}</p>}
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
