// "How we read your search": a short line built from the server's reading of the title query.

import type { Level, Reading } from "./api.ts";

export type ReadingLine = {
  title: string; // the words matched against titles
  showing: string; // the words with typo fixes applied, when there were any ("" otherwise)
  also: string[]; // other forms also searched (fde -> forward deployed engineer)
  close: boolean; // close title matches were added, because exact ones were few
  levels: Level[]; // levels the search words asked for; each is a removable chip
};

/** The parts of the reading worth showing, or null if there is nothing to say. */
export function readingLine(reading: Reading | null | undefined): ReadingLine | null {
  if (!reading) return null;
  const words = reading.words ?? [];
  const fixes = reading.corrections ?? {};
  const fixed = words.map((w) => fixes[w]?.[0] ?? w);
  const showing = fixed.some((w, i) => w !== words[i]) ? fixed.join(" ") : "";
  const also = [...new Set((reading.aliases ?? []).map(([, other]) => other))].filter((o) => o !== fixed.join(" "));
  const line = { title: words.join(" "), showing, also, close: !!reading.fuzzy, levels: reading.levels ?? [] };
  return line.title || line.levels.length ? line : null;
}
