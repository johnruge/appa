import { describe, expect, test } from "vitest";
import { fold, kindOf, type Place, placeName, suggest } from "./places.ts";

const ALL: Place[] = [
  { place: "US", jobs: 900 },
  { place: "US-NY", jobs: 300 },
  { place: "US-NY/New York", jobs: 250 },
  { place: "US-CA", jobs: 280 },
  { place: "US-CA/San Francisco", jobs: 200 },
  { place: "US-NY/Brooklyn", jobs: 20 },
  { place: "GB", jobs: 60 },
  { place: "GB/London", jobs: 55 },
  { place: "GB/New Malden", jobs: 1 },
  { place: "CA", jobs: 40 },
  { place: "CA/Toronto", jobs: 30 },
  { place: "BR/São Paulo", jobs: 5 },
];
const names = (ps: Place[]) => ps.map((p) => p.place);

describe("places", () => {
  test("names", () => {
    expect(placeName("US-NY/New York")).toBe("New York, NY");
    expect(placeName("GB/London")).toBe("London, United Kingdom");
    expect(placeName("US-CA")).toBe("California");
    expect(placeName("CA")).toBe("Canada");
    expect(kindOf("US-CA")).toBe("state");
  });

  test("a state comes before its city of the same name, then the most jobs", () => {
    expect(names(suggest(ALL, "new york", []))).toEqual(["US-NY", "US-NY/New York"]);
    expect(names(suggest(ALL, "new", []))).toEqual(["US-NY", "US-NY/New York", "GB/New Malden"]);
  });

  test("codes and other names find a place", () => {
    expect(names(suggest(ALL, "NY", []))[0]).toBe("US-NY");
    expect(names(suggest(ALL, "uk", []))).toEqual(["GB"]);
    expect(names(suggest(ALL, "usa", []))).toEqual(["US"]);
    expect(names(suggest(ALL, "ca", []))[0]).toBe("US-CA"); // the code CA is the state; Canada by name
    expect(names(suggest(ALL, "canada", []))).toEqual(["CA", "CA/Toronto"]); // and its cities
  });

  test("accents and later words match; chosen places are left out", () => {
    expect(names(suggest(ALL, "sao", []))).toEqual(["BR/São Paulo"]);
    expect(names(suggest(ALL, "francisco", []))).toEqual(["US-CA/San Francisco"]);
    expect(names(suggest(ALL, "london", ["GB/London"]))).toEqual([]);
    expect(fold("  São-Paulo ")).toBe("sao paulo");
  });

  test("an empty box offers the biggest countries and states", () => {
    expect(names(suggest(ALL, "", [], 3))).toEqual(["US", "US-NY", "US-CA"]);
  });
});
