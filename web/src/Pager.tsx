// The page links under the list. They are real links, so a page can be shared, opened in a new tab, and undone with Back.
import { MAX_PAGE, PAGE_SIZE } from "./filters.ts";
import { Link } from "./navigation.tsx";

/** How many pages a count of jobs fills (at least 1, at most what the server numbers). */
export function pageCount(total: number): number {
  return Math.min(MAX_PAGE, Math.max(1, Math.ceil(total / PAGE_SIZE)));
}

/** The page numbers to show: the first, the last, and those around this one, with 0 for a gap ("1 … 4 5 6 … 60"). */
export function pageNumbers(page: number, last: number): number[] {
  const out: number[] = [];
  for (let n = 1; n <= last; n++) {
    if (n === 1 || n === last || Math.abs(n - page) <= 1) out.push(n);
    else if (out[out.length - 1] !== 0) out.push(0);
  }
  // A gap that hides one page takes as much room as the page itself.
  return out.map((n, i) => (n === 0 && (out[i + 1] ?? 0) - (out[i - 1] ?? 0) === 2 ? (out[i - 1] ?? 0) + 1 : n));
}

type Props = { page: number; last: number; address: (page: number) => string; onTurn: () => void };

/** Previous, the page numbers, and Next; nothing when there is only one page. */
export function Pager({ page, last, address, onTurn }: Props) {
  if (last <= 1) return null;
  const link = (to: number, words: string, label?: string) => (
    <Link href={address(to)} keepScroll onClick={onTurn} aria-label={label} aria-current={to === page ? "page" : undefined}>{words}</Link>
  );
  return (
    <nav className="pager" aria-label="Pages">
      <span className="turn">{page > 1 && link(page - 1, "← Previous", "Previous page")}</span>
      <ol className="numbers">
        {pageNumbers(page, last).map((n, i) => (
          <li key={n || `gap ${i}`}>{n ? link(n, n.toLocaleString("en-US"), `Page ${n}`) : <span aria-hidden="true">…</span>}</li>
        ))}
      </ol>
      <span className="of small">{`Page ${page} of ${last}`}</span>
      <span className="turn next">{page < last && link(page + 1, "Next →", "Next page")}</span>
    </nav>
  );
}
