import { expect, test } from "vitest";
import { plainText, readJson } from "./api.ts";

test("bidi overrides and hidden characters are taken out of every string in a reply", () => {
  const reply = JSON.stringify({
    jobs: [{ title: "Engineer \u202Egnp.exe\u202C", company: "A\u200Bcme", location: "\u2066NY\u2069" }],
    reading: { words: ["data\u200Fx"] },
    n: 3,
  });
  expect(readJson(reply)).toEqual({
    jobs: [{ title: "Engineer gnp.exe", company: "Acme", location: "NY" }],
    reading: { words: ["datax"] },
    n: 3,
  });
});

test("newlines, tabs, accents, other scripts and emoji joiners stay", () => {
  const text = "Ingénieur\n\tو日本\u200D👩‍💻";
  expect(plainText(text)).toBe(text);
});
