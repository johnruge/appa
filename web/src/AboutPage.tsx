import { Link } from "./navigation.tsx";
import { useTitle } from "./parts.tsx";

/** What the board is in three notes, then the details behind them, folded. */
export function AboutPage() {
  useTitle("About");
  return (
    <article className="prose">
      <h1>About appa</h1>
      <p className="lede">
        appa reads employers' own career pages, so you see a job the day it goes up, and it tags each job only with
        what the posting actually says.
      </p>

      <div className="notes">
        <section>
          <h2>Straight from the source</h2>
          <p>Jobs come from company job boards, in every field. Each one links to the employer's page, and you apply there.</p>
        </section>
        <section>
          <h2>Tags you can trust</h2>
          <p>Written rules, no AI. A tag is set only when the posting says it plainly, and each job shows the words it came from.</p>
        </section>
        <section>
          <h2>Free, no login</h2>
          <p>Nothing to sign up for. Your searches stay in your address bar; the site doesn't log them.</p>
        </section>
      </div>

      <details className="fold">
        <summary>What each level means</summary>
        <dl className="terms">
          <dt>New grad</dt><dd>Says new grad, recent graduate, early career or class of 2026/27, or asks for no experience.</dd>
          <dt>Entry</dt><dd>Says entry level or junior, a level I title ("Analyst 1"), or asks for up to 2 years.</dd>
          <dt>Intern</dt><dd>Internships, co-ops, placements and working students.</dd>
          <dt>Mid</dt><dd>Asks for 3 to 5 years, or a level II or III title.</dd>
          <dt>Senior</dt><dd>Asks for 6+ years, or a senior, staff, principal, lead or director title.</dd>
          <dt>Any level</dt><dd>Asks for a range from none to senior ("0–10 years"), so it shows under every level. A narrower range shows under each level it spans.</dd>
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

      <p className="aside">
        Want an AI agent to search for you? <Link href="/agents">Connect your agent →</Link>
      </p>
    </article>
  );
}
