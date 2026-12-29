// Which page an address means. Addresses can be typed or shared, so every part may be wrong.

export type Page = { name: "board" } | { name: "job"; id: number | null } | { name: "about" } | { name: "agents" } | { name: "missing" };

/** The page for a path. */
export function readAddress(path: string): Page {
  const clean = path.replace(/\/+$/, "") || "/";
  if (clean === "/") return { name: "board" };
  if (clean === "/about") return { name: "about" };
  if (clean === "/agents") return { name: "agents" };
  const job = /^\/job\/([^/]+)$/.exec(clean);
  if (job) return { name: "job", id: jobId(job[1] ?? "") };
  return { name: "missing" };
}

/** A job id from an address, or null if it isn't a whole number the API could know. */
function jobId(text: string): number | null {
  if (!/^[1-9]\d{0,14}$/.test(text)) return null;
  return Number(text);
}

/** The address of a job's page. */
export function jobAddress(id: number): string {
  return `/job/${id}`;
}

// The board view the person last left for a job, so "All jobs" takes them back to the same view.
let leftFrom = "/";

/** Note the board view being left. */
export function rememberBoard(address: string) {
  leftFrom = address.startsWith("/?") || address === "/" ? address : "/";
}

/** The board view to go back to. */
export function lastBoard(): string {
  return leftFrom;
}
