import { useEffect, useState } from "react";
import { OutLink } from "./navigation.tsx";
import { useTitle } from "./parts.tsx";

const GUIDE = "/llms.txt"; // the instructions an agent reads; this page shows the same file
const EXAMPLE = "/api/jobs?q=data+analyst&level=new_grad,entry&window=7d&sponsorship=yes&limit=5";

/** How to let an AI agent search the board: three steps, the instructions to paste, and a try-it link. */
export function AgentsPage() {
  useTitle("For agents");
  const guide = useGuide();
  const site = location.origin;
  const [copied, setCopied] = useState(false);

  async function copy() {
    if (!guide) return;
    try {
      await navigator.clipboard.writeText(`The board is at ${site}\n\n${guide}`);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <article className="prose">
      <h1>Bring your agent</h1>
      <p className="lede">
        Let your AI agent job-hunt with you. appa has an open JSON API, with no key and no login, so any agent that
        can read a web page can search the board and bring back jobs with proof.
      </p>

      <ol className="steps">
        <li>
          <h2>Give it the instructions</h2>
          <p>
            Send your agent this link: <code>{site}{GUIDE}</code>, or copy the instructions below and paste them in.
            They work in Claude, ChatGPT, Cursor or your own script.
          </p>
        </li>
        <li>
          <h2>Tell it what you want</h2>
          <p>"Find entry-level data analyst jobs from this week that sponsor visas, and tell me why each one fits."</p>
        </li>
        <li>
          <h2>Apply yourself</h2>
          <p>Your agent finds jobs and says why they fit. You decide, and apply on the employer's site.</p>
        </li>
      </ol>

      <section className="guide" aria-label="Instructions for your agent">
        <div className="guide-bar">
          <span className="small">Instructions for your agent</span>
          <button type="button" onClick={copy} disabled={!guide} aria-live="polite">{copied ? "Copied" : "Copy"}</button>
        </div>
        <details className="fold">
          <summary>Read them</summary>
          <pre>{guide ?? "Loading…"}</pre>
        </details>
      </section>

      <details className="fold">
        <summary>Connect it as a tool (MCP)</summary>
        <p>
          If your agent takes MCP servers, give it this address: <code>{site}/mcp</code>. It can then search jobs, read
          one, and match a résumé. It only reads, so it can't apply for you. In Claude Code:
        </p>
        <p><code>claude mcp add --transport http appa {site}/mcp</code></p>
      </details>

      <details className="fold">
        <summary>Try it in your browser</summary>
        <p>
          This asks for five new-grad or entry data analyst jobs from the last week that sponsor visas:{" "}
          <code><OutLink href={EXAMPLE} label="Open the example API request (opens a new tab)">{EXAMPLE}</OutLink></code>
        </p>
      </details>

      <details className="fold">
        <summary>Limits</summary>
        <p>
          Each address may make up to 120 requests a minute and 5,000 a day to each part of the API (jobs, one job,
          counts). Past that, the answer is a 429 with a <code>Retry-After</code> header saying how many seconds to
          wait. Ask for exactly the jobs you want with filters instead of paging through everything, and page
          with <code>cursor</code>.
        </p>
      </details>
    </article>
  );
}

/** The instructions file, as text; null until it arrives. */
function useGuide(): string | null {
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    const stop = new AbortController();
    fetch(GUIDE, { signal: stop.signal })
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(String(r.status)))))
      .then(setText, () => {
        if (!stop.signal.aborted) setText(`The instructions didn't load. Open ${GUIDE} instead.`);
      });
    return () => stop.abort();
  }, []);
  return text;
}
