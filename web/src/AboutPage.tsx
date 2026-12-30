import { Link } from "./navigation.tsx";
import { useTitle } from "./parts.tsx";

/** What the board is in three notes, then the details behind them, folded. */
export function AboutPage() {
  useTitle("About");
  return (
    <article className="prose">
      <h1>About appa</h1>
      <p className="lede">
        appa is a job board for people starting out in the U.S.: new grads, entry level and interns. It reads
        employers' own career pages, so you see a job the day it goes up.
      </p>

      <div className="notes">
        <section>
          <h2>Straight from the source</h2>
          <p>Jobs come from company job boards, in every field. Each one links to the employer's page, and you apply there.</p>
        </section>
        <section>
          <h2>Tags you can trust</h2>
          <p>Written rules set them, never AI. A tag is set only when the posting says it plainly; otherwise the page says "not stated".</p>
        </section>
        <section>
          <h2>Free, no login</h2>
          <p>Nothing to sign up for. Your searches stay in your address bar; the site doesn't log them.</p>
        </section>
      </div>

      <details className="fold">
        <summary>Which jobs are here</summary>
        <p>
          Jobs in the U.S., in every field, that someone starting out can apply to. A job that is only for mid-level or
          senior people is left out, and so is one that is only in another country. A job that just
          says "Remote" stays. If a posting gives no level, it is here as "Unconfirmed", so you can decide.
        </p>
      </details>

      <details className="fold">
        <summary>What each level means</summary>
        <dl className="terms">
          <dt>New grad</dt><dd>Says new grad, recent graduate, early career or class of 2026/27, or asks for no experience.</dd>
          <dt>Entry</dt><dd>Says entry level or junior, a level I title ("Analyst 1"), or asks for up to 2 years.</dd>
          <dt>Intern</dt><dd>Internships, co-ops, placements and working students.</dd>
          <dt>Any level</dt><dd>Asks for a range that starts at none ("0–10 years"), so it shows under New grad and Entry.</dd>
          <dt>Mixed</dt><dd>An entry title that asks for 3+ years. Both facts are shown.</dd>
          <dt>Unconfirmed</dt><dd>The posting gives no level and no years.</dd>
        </dl>
      </details>

      <details className="fold">
        <summary>Dropped, reposted and closed</summary>
        <dl className="terms">
          <dt>Dropped</dt><dd>When the job went up: the employer's own date, or when we first saw it.</dd>
          <dt>Reposted</dt><dd>The company closed a job with the same title and place in the last 30 days and posted it again.</dd>
          <dt>Closed</dt><dd>Gone from the employer's board. Kept as a record, marked closed.</dd>
        </dl>
      </details>

      <details className="fold">
        <summary>How search reads you</summary>
        <p>
          The box searches job titles. It forgives typos and knows short forms ("swe", "FDE"), and it says under the
          box how it read you. Level words like "intern" add that level; remove the chip to search them as plain
          words. Filters live in the address, so a view can be shared.
        </p>
      </details>

      <details className="fold">
        <summary>How résumé matching works</summary>
        <p>
          Your file is read in your browser and never sent. The page takes out what looks like your name, contact
          details, schools, places and dates. It does this by rules, so in an unusual layout it can miss something. What
          is left, your skills and experience, is sent, plus what you say you want. Our server compares it with every
          open job: with what the job is called, the words in its posting and what it means, using a small language
          model that runs on our own server. No outside AI service is used. We don't store your text; what we worked out
          from it is gone within 5 minutes. The text stays in your browser until you remove it.
        </p>
        <p>
          If you say what you want, use a job title. "No sales" leaves out jobs with sales in the title. For place, pay,
          level or remote work, use the filters. The order is a suggestion, so read a posting before you decide.
        </p>
      </details>

      <p className="aside">
        Want an AI agent to search for you? <Link href="/agents">Connect your agent →</Link>
      </p>
    </article>
  );
}
