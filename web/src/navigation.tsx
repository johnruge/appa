// Moving between pages without reloading, with real links so new tabs and copying still work.
import { type AnchorHTMLAttributes, type MouseEvent, useSyncExternalStore } from "react";

/** Listen for address changes, including Back and Forward. */
function subscribe(changed: () => void) {
  window.addEventListener("popstate", changed);
  return () => window.removeEventListener("popstate", changed);
}

/** The current address; the page redraws when it changes. */
export function useAddress(): string {
  return useSyncExternalStore(subscribe, () => location.pathname + location.search + location.hash);
}

/** Go to an address. replace swaps the current history entry instead of adding one (used while typing). */
export function go(to: string, { replace = false, keepScroll = false } = {}) {
  if (to === location.pathname + location.search + location.hash) return;
  if (replace) history.replaceState(null, "", to);
  else history.pushState(null, "", to);
  window.dispatchEvent(new PopStateEvent("popstate")); // browsers send this only for Back and Forward
  if (!keepScroll) window.scrollTo(0, 0);
}

type LinkProps = AnchorHTMLAttributes<HTMLAnchorElement> & { href: string; keepScroll?: boolean };

/** A link within the site that changes pages without reloading. */
export function Link({ keepScroll, ...rest }: LinkProps) {
  function click(e: MouseEvent<HTMLAnchorElement>) {
    rest.onClick?.(e);
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    go(rest.href, { keepScroll });
  }
  return <a {...rest} onClick={click} />;
}

/** A link to an employer's page: a new tab that learns nothing about this site. */
export function OutLink({ href, children, label, className }: { href: string; children: string; label?: string; className?: string }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" aria-label={label} className={className}>
      {children}
    </a>
  );
}
