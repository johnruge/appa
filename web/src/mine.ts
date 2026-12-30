// What the person matches jobs with. It stays in this browser until they remove it; there is no account.
import { useSyncExternalStore } from "react";
import { fitted, type Mine } from "./resume.ts";

const KEY = "appa-resume";
let now: Mine | null | undefined; // undefined until looked up
const listeners = new Set<() => void>();

/** Stored text as a Mine, or null if there is none or it isn't one of ours. */
export function parsed(text: string | null): Mine | null {
  try {
    const got = JSON.parse(text ?? "null");
    if (typeof got?.resume !== "string" || typeof got?.want !== "string") return null;
    const mine = fitted(got);
    return mine.resume || mine.want ? mine : null;
  } catch {
    return null;
  }
}

/** What is stored now. */
export function current(): Mine | null {
  if (now === undefined) {
    try {
      now = parsed(localStorage.getItem(KEY));
    } catch {
      now = null; // storage is switched off: it lasts for this visit only
    }
  }
  return now;
}

/** Keep this, or forget it (null). */
export function keepMine(mine: Mine | null) {
  now = mine && parsed(JSON.stringify(mine));
  try {
    if (now) localStorage.setItem(KEY, JSON.stringify(now));
    else localStorage.removeItem(KEY);
  } catch { /* storage is switched off */ }
  for (const tell of listeners) tell();
}

/** A change made in another tab. This listens for as long as the page is open, also while no list is on screen, so that
a résumé removed there is never used here again. */
function other(e: { key: string | null }) {
  if (e.key !== KEY && e.key !== null) return;
  now = undefined;
  for (const tell of listeners) tell();
}
if (typeof window !== "undefined") window.addEventListener("storage", other);

/** Listen for changes. */
function subscribe(changed: () => void) {
  listeners.add(changed);
  return () => void listeners.delete(changed);
}

/** The person's résumé and wishes, or null. */
export function useMine(): Mine | null {
  return useSyncExternalStore(subscribe, current, () => null);
}
