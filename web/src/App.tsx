import { useEffect, useRef } from "react";
import { AboutPage } from "./AboutPage.tsx";
import { AgentsPage } from "./AgentsPage.tsx";
import { readAddress } from "./address.ts";
import { BoardPage } from "./BoardPage.tsx";
import { JobPage } from "./JobPage.tsx";
import { Link, OutLink, useAddress } from "./navigation.tsx";
import { useTitle } from "./parts.tsx";
import { CODE_URL, MAKER } from "./site.ts";

/** The whole site: one page at a time, chosen by the address, and a footer with one safety note. */
export function App() {
  useAddress();
  const page = readAddress(location.pathname);
  const main = useRef<HTMLElement>(null);

  // Moving to another page doesn't reload, so screen readers must be taken there.
  const last = useRef(page.name);
  useEffect(() => {
    if (last.current !== page.name) main.current?.focus({ preventScroll: true });
    last.current = page.name;
  }, [page.name]);

  return (
    <>
      <header className="top">
        <Link href="/" className="brand" aria-label="appa, all jobs">appa</Link>
        <nav aria-label="Site">
          <Link href="/about">About</Link>
          <Link href="/agents">For agents</Link>
          {MAKER.url && <OutLink href={MAKER.url} label={`Made by ${MAKER.name} (opens a new tab)`}>{`Made by ${MAKER.name}`}</OutLink>}
          {CODE_URL && <OutLink href={CODE_URL} label="The code on GitHub (opens a new tab)">GitHub</OutLink>}
        </nav>
      </header>
      <main ref={main} tabIndex={-1} className={page.name}>
        {page.name === "board" && <BoardPage search={location.search} />}
        {page.name === "job" && <JobPage key={page.id ?? "none"} id={page.id} />}
        {page.name === "about" && <AboutPage />}
        {page.name === "agents" && <AgentsPage />}
        {page.name === "missing" && <MissingPage />}
      </main>
      <footer>
        <p>
          <strong>Apply only on the employer's own site.</strong> A real employer won't ask you to pay, or for bank or
          ID details before an offer. If a posting looks off, look the company up first.
        </p>
      </footer>
    </>
  );
}

/** The page for an address that means nothing here. */
function MissingPage() {
  useTitle("Page not found");
  return (
    <>
      <h1>There is no page here</h1>
      <p><Link href="/">All jobs</Link></p>
    </>
  );
}
