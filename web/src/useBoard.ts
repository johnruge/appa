// Loading the list of jobs page by page (with the API's cursor), the facet counts, and the places.

import { useCallback, useEffect, useRef, useState } from "react";
import { type ApiError, api, type Facets, type Job, type Reading } from "./api.ts";
import { apiParams, type Filters } from "./filters.ts";
import type { Place } from "./places.ts";

export type Board = {
  jobs: Job[];
  cursor: string | null; // where the next page starts; null at the end
  reading: Reading | null;
  total: number | null;
  loading: boolean;
  problem: string;
  scrollY: number; // where the person was, so Back returns them there
};

const EMPTY: Board = { jobs: [], cursor: null, reading: null, total: null, loading: true, problem: "", scrollY: 0 };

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

/** Note how far down the page the person was in this view. */
export function keepScroll(filters: Filters, scrollY: number) {
  const key = apiParams(filters).toString();
  const board = remembered(key);
  if (board) keep(key, { ...board, scrollY });
}

/** The jobs for these filters, newest first, and a way to load the next page. */
export function useBoard(filters: Filters): [Board, () => void, () => void] {
  const key = apiParams(filters).toString();
  const [current, setCurrent] = useState<{ key: string; board: Board }>(() => ({ key, board: remembered(key) ?? EMPTY }));
  const [attempt, setAttempt] = useState(0);
  const stop = useRef<AbortController | null>(null);
  const filtersRef = useRef(filters);
  filtersRef.current = filters;

  /** Show a new state of this view and keep it. */
  const show = useCallback((k: string, board: Board) => {
    setCurrent((was) => (was.key === k ? { key: k, board } : was)); // a late reply for another view is dropped
    if (!board.loading && !board.problem) keep(k, board);
  }, []);

  useEffect(() => {
    const known = remembered(key);
    if (known) {
      setCurrent({ key, board: known });
      return;
    }
    const controller = new AbortController();
    stop.current?.abort();
    stop.current = controller;
    setCurrent({ key, board: EMPTY });
    api.jobs(new URLSearchParams(key), controller.signal).then(
      (page) =>
        show(key, {
          jobs: page.jobs,
          cursor: page.next_cursor,
          reading: page.reading,
          total: page.total_estimate,
          loading: false,
          problem: "",
          scrollY: 0,
        }),
      (e: ApiError) => {
        if (e.code !== "cancelled") show(key, { ...EMPTY, loading: false, problem: e.message });
      },
    );
    return () => controller.abort();
  }, [key, attempt, show]);

  const board = current.key === key ? current.board : (remembered(key) ?? EMPTY);

  /** Load the next page and add it to the list. */
  const more = useCallback(() => {
    if (board.loading || !board.cursor) return;
    const controller = new AbortController();
    stop.current = controller;
    const was = board;
    setCurrent({ key, board: { ...was, loading: true, problem: "" } });
    api.jobs(apiParams(filtersRef.current, was.cursor), controller.signal).then(
      (page) => {
        const seen = new Set(was.jobs.map((j) => j.id));
        const jobs = [...was.jobs, ...page.jobs.filter((j) => !seen.has(j.id))];
        show(key, { ...was, jobs, cursor: page.next_cursor, loading: false, problem: "" });
      },
      (e: ApiError) => {
        if (e.code !== "cancelled") show(key, { ...was, loading: false, problem: e.message });
      },
    );
  }, [board, key, show]);

  /** Ask again from the first page, after a failure. */
  const again = useCallback(() => {
    kept.delete(key);
    setAttempt((n) => n + 1);
  }, [key]);

  return [board, more, again];
}

/** The counts next to each filter option; null until they arrive (or if they can't be had). */
export function useFacets(filters: Filters): Facets | null {
  const params = apiParams(filters);
  params.delete("cursor");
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
