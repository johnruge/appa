import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { expect, test } from "vitest";
import { resolve, type Theme, toKeep } from "./theme.ts";

test("the device decides until a theme is chosen, and choosing the device's own goes back to following it", () => {
  expect(resolve(null, "dark")).toBe("dark");
  expect(resolve("light", "dark")).toBe("light");
  expect(resolve("purple", "light")).toBe("light");
  expect(toKeep("dark", "light")).toBe("dark");
  expect(toKeep("light", "light")).toBeNull();
});

test("the script that runs before the page draws picks the same theme, even with storage off", () => {
  const script = readFileSync(new URL("../public/theme.js", import.meta.url), "utf8");
  const first = (device: Theme, getItem: () => string | null) => {
    const dataset: { theme?: string } = {};
    runInNewContext(script, {
      document: { documentElement: { dataset } }, localStorage: { getItem }, matchMedia: () => ({ matches: device === "dark" }),
    });
    return dataset.theme;
  };
  for (const device of ["light", "dark"] as const) {
    for (const chosen of ["light", "dark", "purple", null]) expect(first(device, () => chosen)).toBe(resolve(chosen, device));
    expect(first(device, () => { throw new Error("storage is off"); })).toBe(device);
  }
});

/** The colors of one theme, from the stylesheet. */
function colors(selector: string): Record<string, string> {
  const css = readFileSync(new URL("./styles.css", import.meta.url), "utf8");
  const block = css.slice(css.indexOf(`${selector} {`)).split("}")[0] ?? "";
  return Object.fromEntries([...block.matchAll(/--(\w+): (#[0-9a-f]{6});/g)].map(([, name, value]) => [name, value]));
}

/** WCAG contrast between two colors. */
function contrast(a: string, b: string): number {
  const light = (hex: string) => {
    const [r = 0, g = 0, bl = 0] = [1, 3, 5].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi = 0, lo = 0] = [light(a), light(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

test("text is readable in both themes, on the page and on the shaded parts", () => {
  for (const selector of [":root", ':root[data-theme="dark"]']) {
    const c = colors(selector);
    for (const ground of ["page", "wash"]) {
      for (const text of ["ink", "muted", "warn", "accent"]) {
        expect(contrast(c[text] ?? "", c[ground] ?? ""), `${selector} ${text} on ${ground}`).toBeGreaterThanOrEqual(4.5);
      }
    }
    expect(contrast(c.rule ?? "", c.page ?? ""), `${selector} rule`).toBeGreaterThanOrEqual(3);
  }
});
