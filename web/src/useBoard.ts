// Loading a page of the list of jobs, the facet counts, and the places.

import { useCallback, useEffect, useState } from "react";
import { type ApiError, api, type Facets, type Job, type Reading } from "./api.ts";
import { apiParams, type Filters } from "./filters.ts";
import type { Place } from "./places.ts";
import type { Mine } from "./resume.ts";

/** How far down the page is, and the table inside it (which scrolls by itself on a big enough screen). */
export type Scroll = { page: number; table: number };

export type Board = {
  jobs: Job[];
  reading: Reading | null;
  total: number | null; // matching jobs on every page together
  loading: boolean;
  problem: string;
  scroll: Scroll; // where the person was, so Back returns them there
};

const EMPTY: Board = { jobs: [], reading: null, total: null, loading: true, problem: "", scroll: { page: 0, table: 0 } };

// Views already loaded, so Back from a job shows the same list at once and at the same place.
const kept = new Map<string, { board: Board; at: number }>();
const KEEP_FOR = 10 * 60_000;
const KEEP_AT_MOST = 12;

/** A loaded view if it is recent enough to show again. */
function remembered(key: string): Board | undefined {
  const entry = kept.get(key);
  return entry && Date.now() - entry.at < KEEP_FOR ? entry.board : undefined;
}

/** Keep a view for Back, forgetting the oldest when there are too many. */
function keep(key: string, board: Board) {
  kept.delete(key);
  kept.set(key, { board, at: Date.now() });
  while (kept.size > KEEP_AT_MOST) kept.delete(kept.keys().next().value as string);
}

/** One view's name: its filters, and what it is matched with when the best match comes first. */
const viewKey = (filters: Filters, mine: Mine | null) => apiParams(filters).toString() + (mine ? `#${JSON.stringify(mine)}` : "");

/** Note how far down the person was in this view. */
export function keepScroll(filters: Filters, mine: Mine | null, scroll: Scroll) {
  const key = viewKey(filters, mine);
  const board = remembered(key);
  if (board) keep(key, { ...board, scroll });
}

/** The jobs already on the page, kept (dimmed) while the next ones load, so the list doesn't blink. */
const waiting = (board: Board): Board => ({ ...board, loading: true, problem: "" });

/** The page of jobs these filters ask for, newest first, or best match first for `mine`, and a way to ask again after a
failure. */
export function useBoard(filters: Filters, mine: Mine | null): [Board, () => void] {
  const key = viewKey(filters, mine);
  const [current, setCurrent] = useState<{ key: string; board: Board }>(() => ({ key, board: remembered(key) ?? EMPTY }));
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const known = remembered(key);
    if (known) {
      setCurrent({ key, board: known });
      return;
    }
    const controller = new AbortController();
    setCurrent((was) => ({ key, board: waiting(was.board) }));
    const params = apiParams(filters);
    (mine ? api.match(params, mine, controller.signal) : api.jobs(params, controller.signal)).then(
      (page) => {
        const board = { ...EMPTY, jobs: page.jobs, reading: page.reading, total: page.total_estimate, loading: false };
        keep(key, board);
        setCurrent((was) => (was.key === key ? { key, board } : was)); // a late reply for another view is dropped
      },
      (e: ApiError) => {
        if (e.code === "cancelled") return;
        setCurrent((was) => (was.key === key ? { key, board: { ...EMPTY, loading: false, problem: e.message } } : was));
      },
    );
    return () => controller.abort();
  }, [key, attempt]); // the key says everything about filters and mine

  const again = useCallback(() => setAttempt((n) => n + 1), []);
  return [current.key === key ? current.board : (remembered(key) ?? waiting(current.board)), again];
}

/** The counts next to each filter option; null until they arrive (or if they can't be had). */
export function useFacets(filters: Filters): Facets | null {
  const params = apiParams(filters);
  params.delete("page"); // the counts are for every page
  const key = params.toString();
  const [facets, setFacets] = useState<{ key: string; facets: Facets } | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    api.facets(new URLSearchParams(key), controller.signal).then(
      (f) => setFacets({ key, facets: f }),
      () => {}, // the counts are a help, not needed: the list still works without them
    );
    return () => controller.abort();
  }, [key]);

  // Old counts stay until new ones come, so the filters don't flicker.
  return facets?.facets ?? null;
}

let placeList: Promise<Place[]> | null = null; // asked for once per visit: it changes every few minutes at most

/** Every place with open jobs, for the location box; empty until it arrives (or if it can't be had). */
export function usePlaces(): Place[] {
  const [places, setPlaces] = useState<Place[]>([]);
  useEffect(() => {
    let live = true;
    placeList ??= api.places().then((r) => r.places, (e) => {
      placeList = null; // try again next time
      throw e;
    });
    placeList.then((p) => live && setPlaces(p), () => {});
    return () => {
      live = false;
    };
  }, []);
  return places;
}
