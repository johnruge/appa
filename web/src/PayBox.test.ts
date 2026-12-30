import { expect, test } from "vitest";
import { MAX_SALARY } from "./filters.ts";
import { readPay, stepPay } from "./PayBox.tsx";

test("an amount reads the way people type it", () => {
  for (const typed of ["85000", "85,000", "$85,000", " 85k ", "85K", "85"]) expect(readPay(typed)).toBe(85_000);
  expect(readPay("1200")).toBe(1200);
  expect(readPay("99999999")).toBe(MAX_SALARY);
});

test("empty and zero mean any pay, and anything else is not an amount", () => {
  for (const typed of ["", " ", "$", "0"]) expect(readPay(typed)).toBeNull();
  for (const typed of ["abc", "k", "-5", "85.5", "123456789", "80k-90k"]) expect(readPay(typed)).toBeUndefined();
});

test("steps land on round amounts, start at 50,000 and end at any pay", () => {
  expect(stepPay(null, true)).toBe(50_000);
  expect(stepPay(null, false)).toBeNull();
  expect([stepPay(80_000, true), stepPay(80_000, false)]).toEqual([85_000, 75_000]);
  expect([stepPay(82_000, true), stepPay(82_000, false)]).toEqual([85_000, 80_000]);
  expect(stepPay(5_000, false)).toBeNull();
  expect(stepPay(MAX_SALARY, true)).toBe(MAX_SALARY);
});
