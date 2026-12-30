import { expect, test } from "vitest";
import { goesBy } from "./MatchBar.tsx";
import { parsed } from "./mine.ts";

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
