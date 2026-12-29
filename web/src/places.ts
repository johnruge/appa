// Places for the location filter. The server names a place by code: a country "US", a U.S. state
// "US-NY", or a city "US-NY/New York" or "GB/London" (see /api/places). This file turns those codes into
// names people read, and finds the places that match what someone types.

export type Place = { place: string; jobs: number };

/** A place code as the server writes it; anything else in an address is dropped. */
export const PLACE = /^[A-Z]{2}(?:-[A-Z]{2})?(?:\/\p{L}[\p{L} .'’-]{0,39})?$/u;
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
// Other names people type for a country.
const COUNTRY_WORDS: Record<string, string[]> = {
  US: ["usa", "america", "united states of america"], GB: ["uk", "britain", "england", "scotland", "wales"],
  AE: ["uae"], KR: ["korea"], NL: ["holland"], CZ: ["czech republic"],
};

let countryNames: Intl.DisplayNames | null | undefined;

/** A country's name in English ("GB" is "United Kingdom"); the code itself if the browser can't say. */
export function countryName(code: string): string {
  if (countryNames === undefined) {
    try {
      countryNames = new Intl.DisplayNames(["en"], { type: "region" });
    } catch {
      countryNames = null;
    }
  }
  try {
    return countryNames?.of(code) ?? code;
  } catch {
    return code;
  }
}

type Parts = { country: string; state: string; city: string };

/** The pieces of a place code: "US-NY/New York" is the U.S., New York state, New York city. */
export function partsOf(place: string): Parts {
  const [area = "", city = ""] = place.split("/", 2);
  const [country = "", state = ""] = area.split("-", 2);
  return { country, state, city };
}

/** What kind of place a code is. */
export function kindOf(place: string): "city" | "state" | "country" {
  const p = partsOf(place);
  return p.city ? "city" : p.state ? "state" : "country";
}

/** A place's name for a chip: "New York, NY", "London, United Kingdom", "California", "Canada". */
export function placeName(place: string): string {
  const { country, state, city } = partsOf(place);
  if (city) return `${city}, ${country === "US" && state ? state : state || countryName(country)}`;
  if (state) return country === "US" ? STATES[state] ?? state : `${state}, ${countryName(country)}`;
  return countryName(country);
}

/** What a suggestion says under its name: "City", "State", "Country". */
export function placeKind(place: string): string {
  return { city: "City", state: "State", country: "Country" }[kindOf(place)];
}

/** Text folded for matching: lower case, accents off, punctuation as spaces ("São Paulo" is "sao paulo"). */
export function fold(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

/** Everything a place can be found by: its name, its codes and other names for its country. */
function words(place: string): string[] {
  const { country, state, city } = partsOf(place);
  if (city) return [city, placeName(place)];
  if (state) return [STATES[state] ?? state, state];
  return [countryName(country), country, ...(COUNTRY_WORDS[country] ?? [])];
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
  if (!typed) return all.filter((p) => !chosen.includes(p.place) && kindOf(p.place) !== "city").slice(0, limit);
  return all
    .filter((p) => !chosen.includes(p.place))
    .map((p) => ({ p, s: score(p.place, typed) }))
    .filter((x) => x.s > 0)
    .sort((a, b) => b.s - a.s || b.p.jobs - a.p.jobs)
    .slice(0, limit)
    .map((x) => x.p);
}
