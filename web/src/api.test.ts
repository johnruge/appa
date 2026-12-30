import { expect, test, vi } from "vitest";
import { ApiError, patiently, plainText, readJson } from "./api.ts";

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

test("a server that is starting is asked again; other problems, and one that never starts, are told", async () => {
  vi.useFakeTimers();
  const starting = new ApiError("starting", "Starting up.", 503, 20);
  let asked = 0;
  const later = patiently(() => (++asked < 3 ? Promise.reject(starting) : Promise.resolve("jobs")));
  await vi.advanceTimersByTimeAsync(10_000);
  expect(await later).toBe("jobs");
  expect(asked).toBe(3);

  for (const problem of [new ApiError("rate_limited", "Slow down.", 429, 20), new ApiError("unavailable", "Broken.", 503)]) {
    asked = 0;
    await expect(patiently(() => (asked++, Promise.reject(problem)))).rejects.toBe(problem);
    expect(asked).toBe(1);
  }

  const never = expect(patiently(() => Promise.reject(starting))).rejects.toBe(starting);
  await vi.advanceTimersByTimeAsync(5 * 60_000);
  await never;
  vi.useRealTimers();
});
