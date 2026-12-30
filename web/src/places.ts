// Places for the location filter. The server names a place by code: a U.S. state "US-NY", or a city
// "US-NY/New York" (see /api/places). This file turns those codes into names people read, and finds the
// places that match what someone types. Every job is in the U.S., so there is no country to pick.

export type Place = { place: string; jobs: number };

/** A place code as the server writes it; anything else in an address is dropped. */
export const PLACE = /^US-[A-Z]{2}(?:\/\p{L}[\p{L} .'’-]{0,39})?$/u;
export const MAX_PLACES = 10;

const STATES: Record<string, string> = {
  AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CA: "California", CO: "Colorado", CT: "Connecticut",
  DE: "Delaware", DC: "Washington, D.C.", FL: "Florida", GA: "Georgia", HI: "Hawaii", ID: "Idaho", IL: "Illinois",
  IN: "Indiana", IA: "Iowa", KS: "Kansas", KY: "Kentucky", LA: "Louisiana", ME: "Maine", MD: "Maryland",
  MA: "Massachusetts", MI: "Michigan", MN: "Minnesota", MS: "Mississippi", MO: "Missouri", MT: "Montana",
  NE: "Nebraska", NV: "Nevada", NH: "New Hampshire", NJ: "New Jersey", NM: "New Mexico", NY: "New York",
  NC: "North Carolina", ND: "North Dakota", OH: "Ohio", OK: "Oklahoma", OR: "Oregon", PA: "Pennsylvania",
  RI: "Rhode Island", SC: "South Carolina", SD: "South Dakota", TN: "Tennessee", TX: "Texas", UT: "Utah",
  VT: "Vermont", VA: "Virginia", WA: "Washington", WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming",
  PR: "Puerto Rico",
};

/** The pieces of a place code: "US-NY/New York" is New York state, New York city. */
function partsOf(place: string): { state: string; city: string } {
  const [area = "", city = ""] = place.split("/", 2);
  return { state: area.slice(3), city };
}

/** A place's name for a chip: "New York, NY", "California". */
export function placeName(place: string): string {
  const { state, city } = partsOf(place);
  return city ? `${city}, ${state}` : STATES[state] ?? state;
}

/** What a suggestion says under its name: "City" or "State". */
export function placeKind(place: string): string {
  return partsOf(place).city ? "City" : "State";
}

/** Text folded for matching: lower case, accents off, punctuation as spaces ("São Paulo" is "sao paulo"). */
export function fold(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

/** Everything a place can be found by: "New York, NY" and "New York", or "California" and "CA". */
function words(place: string): string[] {
  const { state, city } = partsOf(place);
  return [placeName(place), city || state];
}

/** How well typed text matches a place: 3 the whole name or a code, 2 the start of its name, 1 the start
 * of a later word, 0 not at all. */
function score(place: string, typed: string): number {
  let best = 0;
  for (const w of words(place).map(fold)) {
    if (w === typed) return 3;
    if (w.startsWith(typed)) best = Math.max(best, 2);
    else if (` ${w}`.includes(` ${typed}`)) best = Math.max(best, 1);
  }
  return best;
}

/** The places that match what was typed, best first: better matches, then the most jobs (so a state
 * comes before its own city, which can't have more). Places already chosen are left out. */
export function suggest(all: Place[], text: string, chosen: string[], limit = 8): Place[] {
  const typed = fold(text);
  return all
    .filter((p) => typed && PLACE.test(p.place) && !chosen.includes(p.place))
    .map((p) => ({ p, s: score(p.place, typed) }))
    .filter((x) => x.s > 0)
    .sort((a, b) => b.s - a.s || b.p.jobs - a.p.jobs)
    .slice(0, limit)
    .map((x) => x.p);
}
