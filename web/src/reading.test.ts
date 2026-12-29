import { expect, test } from "vitest";
import type { Reading } from "./api.ts";
import { readingLine } from "./reading.ts";

const base: Reading = { q: "", words: [], levels: [], level_words: [], aliases: [], corrections: {}, related: [], fuzzy: false, summary: "" };

test("nothing to say", () => {
  expect(readingLine(null)).toBeNull();
  expect(readingLine(base)).toBeNull();
});

test("typo fixes become 'showing'", () => {
  const line = readingLine({ ...base, words: ["foward", "deployed", "enginer"], corrections: { foward: ["forward"], enginer: ["engineer", "engineers"] } });
  expect(line?.showing).toBe("forward deployed engineer");
  expect(line?.title).toBe("foward deployed enginer");
});

test("aliases and levels", () => {
  const line = readingLine({ ...base, words: ["fde"], aliases: [["fde", "forward deployed engineer"], ["fde", "forward deployed engineer"]], levels: ["intern"], level_words: ["intern"], fuzzy: true });
  expect(line).toEqual({ title: "fde", showing: "", also: ["forward deployed engineer"], close: true, levels: ["intern"] });
});

test("only level words", () => {
  expect(readingLine({ ...base, levels: ["new_grad"], level_words: ["new grad"] })?.levels).toEqual(["new_grad"]);
});
