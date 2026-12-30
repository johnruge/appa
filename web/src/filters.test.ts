import { describe, expect, test } from "vitest";
import { addressQuery, apiParams, changed, DEFAULTS, type Filters, isDay, readFilters, toggle } from "./filters.ts";

describe("readFilters", () => {
  test("an empty address is the defaults: new grad and entry", () => {
    expect(readFilters("")).toEqual(DEFAULTS);
    expect(DEFAULTS.levels).toEqual(["new_grad", "entry"]);
  });

  test("reads every filter", () => {
    const f = readFilters(
      "?q=data+analyst&level=intern,mixed&window=3d&sponsorship=yes,unknown&citizenship=not_mentioned" +
        "&clearance=not_mentioned&workplace=remote&job_type=full_time&family=software,data_ml" +
        "&salary_min=60000&deadline_within=14&hide_reposts=1&level_words=0" +
        "&place=US-NY/New%20York,US-CA&sort=match",
    );
    expect(f).toEqual({
      q: "data analyst",
      levels: ["intern", "mixed"],
      levelWords: false,
      window: "3d",
      sponsorship: ["unknown", "yes"],
      citizenship: "not_mentioned",
      clearance: "not_mentioned",
      workplace: ["remote"],
      jobType: ["full_time"],
      family: ["software", "data_ml"],
      salaryMin: 60000,
      deadlineWithin: 14,
      hideReposts: true,
      place: ["US-NY/New York", "US-CA"],
      match: true,
      page: 1,
    });
  });

  test("keeps only places written the way the server writes them", () => {
    expect(readFilters("?place=new%20york,US-NY,US-NY,us-ca,US-NY/%3Cb%3E,US-CA/Ca%C3%B1on%20City").place)
      .toEqual(["US-NY", "US-CA/Cañon City"]);
    const eleven = Array.from({ length: 11 }, (_, i) => `US-${"ABCDEFGHIJK"[i]}A`).join(",");
    expect(readFilters(`?place=${eleven}`).place).toHaveLength(10);
  });

  test("older addresses: a state on its own still works, and a country or a senior level asks for nothing", () => {
    expect(readFilters("?region=ny").place).toEqual(["US-NY"]);
    expect(readFilters("?place=US-CA&region=NY&country=US").place).toEqual(["US-CA", "US-NY"]);
    expect(readFilters("?country=GB&place=GB/London,US&region=zzz&level=senior,mid")).toEqual(DEFAULTS);
    expect(readFilters("?level=entry,mid").levels).toEqual(["entry"]);
  });

  test("places go to the API and the address as one comma list", () => {
    const f = readFilters("?place=US-NY/New%20York,US-CA");
    expect(apiParams(f).get("place")).toBe("US-NY/New York,US-CA");
    expect(readFilters(addressQuery(f)).place).toEqual(["US-NY/New York", "US-CA"]);
  });

  test("level=all means every level", () => {
    expect(readFilters("?level=all").levels).toEqual([]);
  });

  test("drops unknown and bad values", () => {
    const f = readFilters(
      "?level=boss&window=yesterday&sponsorship=maybe,yes&workplace=moon&salary_min=-5&deadline_within=9999" +
        "&citizenship=maybe&clearance=required&hide_reposts=perhaps",
    );
    expect(f.levels).toEqual(DEFAULTS.levels); // only unknown levels: the default
    expect(f.window).toBe("90d");
    expect(f.sponsorship).toEqual(["yes"]);
    expect(f.workplace).toEqual([]);
    expect(f.salaryMin).toBeNull();
    expect(f.deadlineWithin).toBeNull();
    expect(f.citizenship).toBe("");
    expect(f.clearance).toBe("required");
    expect(f.hideReposts).toBe(false);
  });

  test("keeps the board's order and drops repeats", () => {
    expect(readFilters("?level=mixed,new_grad,mixed").levels).toEqual(["new_grad", "mixed"]);
  });

  test("a day window must be a real day", () => {
    expect(readFilters("?window=2026-12-27").window).toBe("2026-12-27");
    expect(readFilters("?window=2026-02-30").window).toBe("90d");
    expect(readFilters("?window=2026-11").window).toBe("2026-11");
    expect(readFilters("?window=2026-13").window).toBe("90d");
    expect(readFilters("?window=all").window).toBe("all");
    expect(readFilters("?window=month").window).toBe("month");
    expect(isDay("1999-12-31")).toBe(false);
  });

  test("cuts very long searches", () => {
    expect(readFilters(`?q=${"a".repeat(500)}`).q).toHaveLength(200);
  });
});

describe("addressQuery", () => {
  test("defaults make a bare address", () => {
    expect(addressQuery(DEFAULTS)).toBe("");
    expect(addressQuery({ ...DEFAULTS, q: "   " })).toBe("");
  });

  test("writes only what differs from the default", () => {
    expect(addressQuery({ ...DEFAULTS, q: "nurse", hideReposts: true })).toBe("?q=nurse&hide_reposts=1");
    expect(addressQuery({ ...DEFAULTS, levels: [] })).toBe("?level=all");
    expect(addressQuery({ ...DEFAULTS, levels: ["entry", "new_grad"] })).toBe(""); // the default, in any order
  });

  test("round trips through the address", () => {
    const views: Filters[] = [
      DEFAULTS,
      { ...DEFAULTS, levels: [] },
      { ...DEFAULTS, q: "forward deployed engineer ", levels: ["intern"], levelWords: false, window: "2026-12-01" },
      {
        ...DEFAULTS,
        sponsorship: ["yes"],
        citizenship: "not_mentioned",
        clearance: "not_mentioned",
        workplace: ["remote", "hybrid"],
        jobType: ["internship"],
        family: ["healthcare"],
        salaryMin: 0,
        deadlineWithin: 7,
        hideReposts: true,
        window: "1d",
        place: ["US-CA"],
        page: 12,
      },
    ];
    for (const f of views) expect(readFilters(addressQuery(f))).toEqual(f);
  });
});

describe("apiParams", () => {
  test("sends the default levels", () => {
    expect(apiParams(DEFAULTS).toString()).toBe("window=90d&level=new_grad%2Centry");
    expect(addressQuery(DEFAULTS)).toBe(""); // the 3-month default stays out of the address
    expect(addressQuery({ ...DEFAULTS, window: "all" })).toBe("?window=all");
  });

  test("sends no level when every level is wanted, and the page after the first", () => {
    const p = apiParams({ ...DEFAULTS, levels: [], q: "nurse", page: 3 });
    expect(p.get("level")).toBeNull();
    expect(p.get("q")).toBe("nurse");
    expect(p.get("page")).toBe("3");
    expect(apiParams(DEFAULTS).has("page")).toBe(false);
  });

  test("uses only the API's parameter names", () => {
    const p = apiParams(readFilters("?q=x&level=mixed&window=7d&sponsorship=no&citizenship=not_mentioned&clearance=not_mentioned" +
      "&workplace=onsite&job_type=contract&family=legal&salary_min=1&deadline_within=2&hide_reposts=1&level_words=0&place=US-TX&page=2"));
    const allowed = ["q", "level", "window", "sponsorship", "citizenship", "clearance", "workplace", "place",
      "job_type", "family", "salary_min", "deadline_within", "hide_reposts", "level_words", "page", "limit"];
    for (const name of p.keys()) expect(allowed).toContain(name);
    expect([...p.keys()]).toHaveLength(15);
  });
});

test("toggle adds and removes", () => {
  expect(toggle(["a"], "b")).toEqual(["a", "b"]);
  expect(toggle(["a", "b"], "a")).toEqual(["b"]);
});

test("changed ignores the search words and the page", () => {
  expect(changed({ ...DEFAULTS, q: "nurse", page: 4 })).toBe(false);
  expect(changed({ ...DEFAULTS, workplace: ["remote"] })).toBe(true);
});

test("a page in the address must be a whole number the server numbers, or it is page 1", () => {
  expect(readFilters("?page=7").page).toBe(7);
  for (const bad of ["0", "-1", "201", "1.5", "two", ""]) expect(readFilters(`?page=${bad}`).page, bad).toBe(1);
  expect(addressQuery({ ...DEFAULTS, page: 2 })).toBe("?page=2");
});
