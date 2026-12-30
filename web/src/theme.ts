// Light or dark. The page follows the device until someone uses the switch, and the choice stays in this browser only.
// public/theme.js sets the first one before the page draws.
import { useEffect, useState } from "react";

export type Theme = "light" | "dark";

const KEY = "theme"; // public/theme.js reads it too

/** The theme to show: the one chosen, or the device's when none is (or something else is stored). */
export function resolve(chosen: string | null, device: Theme): Theme {
  return chosen === "light" || chosen === "dark" ? chosen : device;
}

/** What to keep after a switch: nothing when it matches the device, so the page goes back to following it. */
export function toKeep(wanted: Theme, device: Theme): Theme | null {
  return wanted === device ? null : wanted;
}

const deviceDark = () => matchMedia("(prefers-color-scheme: dark)");
const device = (): Theme => (deviceDark().matches ? "dark" : "light");

/** The stored choice; null when there is none or storage is off. */
function stored(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

/** Store the choice, or forget it. With storage off, the switch still works until the page is reloaded. */
function store(choice: Theme | null) {
  try {
    if (choice) localStorage.setItem(KEY, choice);
    else localStorage.removeItem(KEY);
  } catch {
    // Nothing to do: see above.
  }
}

/** The theme now, and a switch to the other one. Follows the device's setting and other tabs as they change. */
export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(() => resolve(document.documentElement.dataset.theme ?? null, device()));

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    const again = () => setTheme(resolve(stored(), device()));
    const media = deviceDark();
    media.addEventListener("change", again);
    window.addEventListener("storage", again);
    return () => {
      media.removeEventListener("change", again);
      window.removeEventListener("storage", again);
    };
  }, []);

  function flip() {
    const wanted = theme === "dark" ? "light" : "dark";
    store(toKeep(wanted, device()));
    setTheme(wanted);
  }
  return [theme, flip];
}
