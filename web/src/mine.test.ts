import { expect, test, vi } from "vitest";
import { goesBy } from "./MatchBar.tsx";
import { parsed } from "./mine.ts";

test("a résumé removed in another tab is gone here too, also while no list is on screen", async () => {
  const stored = new Map([["appa-resume", '{"resume":"SQL","want":""}']]);
  const page = new EventTarget();
  vi.stubGlobal("window", page);
  vi.stubGlobal("localStorage", { getItem: (k: string) => stored.get(k) ?? null });
  vi.resetModules();
  const mine = await import("./mine.ts");
  expect(mine.current()?.resume).toBe("SQL");
  stored.clear();
  page.dispatchEvent(Object.assign(new Event("storage"), { key: "other" }));
  expect(mine.current()?.resume).toBe("SQL");
  page.dispatchEvent(Object.assign(new Event("storage"), { key: "appa-resume" }));
  expect(mine.current()).toBeNull();
  vi.unstubAllGlobals();
});

test("only what this page wrote is read back", () => {
  expect(parsed(JSON.stringify({ resume: " SQL ", want: "analyst" }))).toEqual({ resume: "SQL", want: "analyst" });
  for (const other of [null, "", "{", "null", "[]", "3", '{"resume":"x"}', '{"resume":1,"want":"a"}', '{"resume":" ","want":""}']) {
    expect(parsed(other), String(other)).toBeNull();
  }
});

test("the line says what the matching goes by", () => {
  expect(goesBy({ resume: "x", want: "nurse" })).toBe("your résumé and “nurse”");
  expect(goesBy({ resume: "x", want: "" })).toBe("your résumé");
  expect(goesBy({ resume: "", want: "nurse" })).toBe("“nurse”");
});
