import { describe, expect, test } from "vitest";
import { fold, type Place, placeKind, placeName, suggest } from "./places.ts";

const ALL: Place[] = [
  { place: "US-NY", jobs: 300 },
  { place: "US-CA", jobs: 280 },
  { place: "US-NY/New York", jobs: 250 },
  { place: "US-CA/San Francisco", jobs: 200 },
  { place: "US-DC", jobs: 90 },
  { place: "US-DC/Washington", jobs: 85 },
  { place: "US-WA", jobs: 60 },
  { place: "US-NY/Brooklyn", jobs: 20 },
  { place: "US-CT/New Haven", jobs: 5 },
  { place: "US-CO/Cañon City", jobs: 2 },
];
const names = (ps: Place[]) => ps.map((p) => p.place);

describe("places", () => {
  test("names", () => {
    expect(placeName("US-NY/New York")).toBe("New York, NY");
    expect(placeName("US-CA")).toBe("California");
    expect([placeKind("US-CA"), placeKind("US-NY/New York")]).toEqual(["State", "City"]);
  });

  test("a state comes before its city of the same name, then the most jobs", () => {
    expect(names(suggest(ALL, "new york", []))).toEqual(["US-NY", "US-NY/New York"]);
    expect(names(suggest(ALL, "new", []))).toEqual(["US-NY", "US-NY/New York", "US-CT/New Haven"]);
  });

  test("a state's code finds the state, not its cities", () => {
    expect(names(suggest(ALL, "NY", []))[0]).toBe("US-NY");
    expect(names(suggest(ALL, "ca", []))[0]).toBe("US-CA");
    expect(names(suggest(ALL, "washington", []))).toEqual(["US-DC/Washington", "US-WA", "US-DC"]);
  });

  test("accents and later words match; chosen places are left out", () => {
    expect(names(suggest(ALL, "canon", []))).toEqual(["US-CO/Cañon City"]);
    expect(names(suggest(ALL, "francisco", []))).toEqual(["US-CA/San Francisco"]);
    expect(names(suggest(ALL, "brooklyn", ["US-NY/Brooklyn"]))).toEqual([]);
    expect(fold("  São-Paulo ")).toBe("sao paulo");
  });

  test("an empty box and places outside the U.S. suggest nothing", () => {
    expect(suggest(ALL, "", [])).toEqual([]);
    expect(suggest([{ place: "US", jobs: 9 }, { place: "GB/London", jobs: 4 }], "london", [])).toEqual([]);
  });
});
