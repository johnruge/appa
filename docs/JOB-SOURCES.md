# Where the job board gets its postings

Every source appa reads, how it's read, and whether its jobs may be shown on the public board
(`public_use`). Terms change: re-check a provider's terms before relying on a class below, and read
the "Caveat" at the end. The tables at the bottom are generated from the code, so they always match
what's registered.

## The four public_use classes

Each source module sets `public_use` and starts its `terms` string with `Public use: <class>, <why>.`
A test (tests/feeds/test_public_use.py) checks that every registered source has a valid class and a
reason, and that no aggregator is `allowed`.

| Class | Meaning | Who gets it |
|---|---|---|
| `allowed` | Show facts (title, company, place, dates, tags, short quotes) and link to the employer's posting | An employer's own board on its ATS: Greenhouse, Lever, Ashby, Workday, Oracle HCM, iCIMS, Eightfold, Phenom, Workable, Recruitee and the other ATS adapters |
| `attribution` | Allowed, with credit to the source and a link to it | USAJOBS (OPM's terms allow republishing public data unaltered, with credit), Adzuna and The Muse (their APIs are for publishers who link back), Remote OK and Jobicy (credit and link required) |
| `discovery_only` | Never show its rows. Use its links only to find employer boards, then publish the employer's own posting | GitHub new-grad lists (Simplify, Jobright, ApplyGuy, Speedyapply...), Hacker News, job boards with no reuse terms, JSearch |
| `forbidden` | Not read at all | Nothing: a source whose terms or robots.txt forbid a public service has no adapter (see "Not used, on purpose"). A test keeps it that way; `forbidden` is only the fallback for an unknown value |

The publishing rule (docs/board-spec.md): a job is public only if a source that saw it is `allowed` or
`attribution` **and** its link is the employer's own page. So an `attribution` aggregator (Adzuna,
The Muse) only adds a job when its link resolves to an employer page; the job's own ATS board is the
better route. Whole descriptions are never shown, from any source: only short quotes (docs/board-spec.md).

## How each kind of source is read

- **ATS boards** (appa/feeds/boards): one company per call, through the public JSON or XML feed the
  employer's own careers page uses. No login, no key. The poller reads every open job on a board.
  - Greenhouse: `GET boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true`, one request for the
    whole board (US and EU boards). posted_at is `first_published`, not `updated_at`. Hints come from
    the board's custom `metadata` fields (employment type, workplace, pay range) and the department.
  - Lever: `GET api.lever.co/v0/postings/{slug}?mode=json` (EU: `api.eu.lever.co`), 100 a page.
    posted_at is `createdAt`; hints from `categories.commitment`, `workplaceType`, `country`,
    `salaryRange`.
  - Ashby: `GET api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true`, one request.
    posted_at is `publishedAt`; hints from `employmentType`, `workplaceType` (else `isRemote`), the
    compensation summary and the postal address country.
  - Workday: `POST {tenant}.{wdN}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs` with an **empty**
    search, which Workday returns newest first, so every kind of job is read. Paging stops at the end
    of the board, at 100 pages, or early once a whole page is already known (`seen` IDs) or older than
    `since`; `workday.read()` says whether the read was complete (only complete reads may close jobs).
    posted_at comes from `postedOn` ("Posted 3 Days Ago"). The text is one detail request per job.
  - The other adapters are described in their module docstrings; the table below says which return
    full text in the list and which need one request per posting.
- **Search APIs** (USAJOBS, Adzuna, The Muse, JSearch): `FeedOptions.queries`
  defaults to software titles, so these sources swap in broad early-career words from
  appa/feeds/queries.py (`entry level`, `new grad`, `recent graduate`, `graduate program`, `junior`,
  `trainee`, `associate`, `apprentice`, `internship`) unless the caller chose its own queries.
  USAJOBS also runs one search for the Pathways hiring paths (recent graduates and students) and
  marks those `new_grad` / `intern`. The Muse asks for Entry Level and Internship jobs in every
  category.
- **Lists and feeds** (GitHub new-grad repos, RSS boards, Hacker News): one file or feed per run.
  Most are `discovery_only`: their links feed board discovery.

## Sites that show a browser check

Some sites answer the poller with a browser check ("enable JavaScript and cookies to continue") instead of the jobs.
appa doesn't try to get past it: it leaves the whole server alone for 10 minutes, and twice as long after each further
check in a row, up to a day. After each pause one single request finds out whether the site lets appa in; if it does,
reading goes on by itself, and none of the boards there count as failing. Boards ask first, and one that was refused lets
the others go before it; after two checks in a row
single job pages wait an hour longer than boards, and the jobs of a refused board come last. When a
later page of a board is refused, the pages that came (the newest jobs) are kept.

Workday's servers in the day up to 30 Dec 2026, asked from appa's server: `wd1`, `wd3` and `wd5` (754 boards) refused
381 of 388 reads; `wd501`, `wd503`, `wd504`, `wd115` and three small ones (89 boards) refused two thirds of them or more;
`wd10`, `wd12`, `wd108` and three small ones (184 boards) refused none. Each server that refused got at most about 20
reads an hour, so asking less often doesn't change the answer.

## Finding boards: appa/feeds/discover.py

`python -m appa.feeds.discover --sqlite data/appa.sqlite` gathers candidate boards and checks each one
live, then writes appa/feeds/seeds/boards.csv (`ats,slug,company`). Candidates come from:

- a local appa SQLite file's `boards` table (only `ats`, `slug`, `company`; opened read-only);
- the boards already in the seed file;
- every link in the public GitHub new-grad lists (SimplifyJobs New-Grad and Summer 2027 internships,
  ApplyGuy, coconight, Speedyapply, harrycodingnow, Tar-ive, QuantScraper, ResuMax), run through each
  adapter's `board_of`;
- hiring YC companies from the yc-oss dataset (github.com/yc-oss/api), probed on Ashby then Greenhouse
  by a slug guessed from their website or name (a Greenhouse hit must carry the same company name);
- a short hand-made list of large non-tech employers on Workday.

A board is kept only if its API lists at least one job. Internal or invite-only Workday sites
(internal, private, recall, referral, confidential...) and case duplicates are dropped. Only registered
ATSs are probed.

Politeness is enforced in one place, the `Polite` transport every request goes through: one request
per second per site (all Workday tenants on one `wdN` cluster count as one site), a hard cap on total
requests (`--max-requests`), and a site that answers 429 is not asked again in that run. Use
`--only workday` to re-check one ATS later and keep the rest of the seed file; `--dry-run` only counts
candidates. `--progress FILE` saves every check as it finishes, so a stopped run resumes without asking
again (and `--max-requests 0` with a progress file just writes the seeds from what's been checked).

## Not used, on purpose

Removed because their terms or robots.txt don't allow a public service (personal use only, no
crawlers, or no republishing): Microsoft and Google careers, SmartRecruiters, SuccessFactors, UKG,
ApplicantPro, Remotive, Himalayas, We Work Remotely, Jooble, Working Nomads, Jobspresso, NoDesk,
RemoteFirstJobs, VueJobs, SerpApi, TheirStack, jobdataapi, Zapply and hirly. Their employers' jobs still
arrive when a company's own board is on a supported ATS.

Amazon and Apple (terms forbid automated collection), Meta (robots.txt and terms), Tesla (bot
protection), Jobvite (no public feed), Dover (terms forbid it), Careerjet (publisher accounts only),
Indeed (API retired), LinkedIn, Glassdoor, Handshake, ZipRecruiter, Wellfound, Built In, YC Work at a
Startup, Hiring Cafe, Otta/Welcome to the Jungle, Levels.fyi (terms forbid automated access or need a
license). YC companies are reached through their own Ashby/Greenhouse/Lever boards instead. Dayforce
was looked at: its job search API refuses requests without a browser session, so there's no adapter.

## Caveat

None of this is legal advice. Several terms findings are second-hand. Greenhouse, Lever and Ashby publish no terms for their
keyless APIs; they document them for building job sites, and industry practice is facts plus a link
out. Whoever runs a copy of appa should review each class (ideally with a lawyer's read on the quotes)
before showing jobs publicly.

## Every source appa reads

<!-- GENERATED by `python -m appa.feeds.catalog`: do not edit below -->

30 list sources and 36 ATS board types.

### List sources (many companies per call)

| Source | Needs | In `all` | Public use | Why | What |
|---|---|---|---|---|---|
| `adzuna` | ADZUNA_APP_KEY, ADZUNA_APP_ID | yes | `attribution` | the API is meant for publishers who show results crediting Adzuna and linking its listing | Adzuna search API: aggregated US postings from many boards and employer sites, newest first |
| `ambicuity_newgradjobs` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | ambicuity New-Grad-Jobs (jobs.riteshrana.engineer): new-grad/entry roles scraped from ~900 employer ATS boards every 30 min; tech categories only |
| `applyguy_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | ApplyGuy 2027-New-Grad-Jobs (GitHub): mostly U.S. new-grad/entry-level SWE roles, last 60 days, ~15 min refresh |
| `arbeitnow` | nothing | yes | `discovery_only` | an aggregator whose reuse terms are unclear; only to find employer boards | Arbeitnow job board API: ATS-sourced jobs, mostly Europe/Germany, with full descriptions, hourly |
| `authenticjobs` | nothing | yes | `discovery_only` | a job board (not the employer) with no stated reuse terms; only to find employer boards | Authentic Jobs RSS: US developer and design roles |
| `coconight_na_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | coconight01 2027 North America New Grad Jobs (GitHub): ~3k merged new-grad roles, daily |
| `cryptojobslist` | nothing | yes | `discovery_only` | a job board with no stated reuse terms, pages behind a bot check; only to find employer boards | CryptoJobsList RSS: web3, crypto and fintech roles |
| `dreamworkhq_newgrad_swe` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | dreamworkhq New-Grad-Software-Engineer-Jobs (GitHub): entry-level US SWE/data/security roles crawled from career pages, daily, with salary; links go to dreamwo… |
| `findwork` | FINDWORK_API_KEY | no | `discovery_only` | an aggregator of other boards; only to find employer boards | Findwork.dev: tech jobs aggregated from HN, YC, Remote OK, WeWorkRemotely and more (API key) |
| `harrycodingnow_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | harrycodingnow new-grad-2027-tracker (GitHub): bot-scraped 2027 new-grad SWE/AI roles in the US, full text + direct ATS links, updated every few hours |
| `hn_jobstories` | nothing | yes | `discovery_only` | posts belong to their authors; only to find employer boards | Hacker News job stories (news.ycombinator.com/jobs): the 'X (YC S19) Is Hiring' posts |
| `hn_whoishiring` | nothing | yes | `discovery_only` | comments belong to their authors; only to find employer boards | Hacker News 'Ask HN: Who is hiring?' monthly thread (via Algolia HN API), one listing per company comment |
| `jobicy` | nothing | yes | `attribution` | Jobicy asks for credit and a link to its listing | Jobicy remote jobs API: remote software/data/DevOps/QA/security roles from the last 7 days |
| `jobright_swe_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | Jobright.ai 2026-Software-Engineer-New-Grad (GitHub): new-grad SWE roles from the last ~7 days, several updates a day; links are jobright.ai pages |
| `jsearch` | RAPIDAPI_KEY | no | `discovery_only` | Google for Jobs results from many aggregators; use the links only to find employer boards | JSearch (RapidAPI): Google for Jobs results; free plan 200 requests/month |
| `larajobs` | nothing | yes | `discovery_only` | a job board with no published terms; only to find employer boards | LaraJobs RSS: PHP/Laravel roles |
| `python_jobs` | nothing | yes | `discovery_only` | a community job board with no reuse terms; only to find employer boards | Python.org job board RSS |
| `quantscraper_quant_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | QuantScraper Quant-Internships-New-Grad-2027 (GitHub): graduate roles at ~50 quant firms, worldwide |
| `remoteok` | nothing | yes | `attribution` | API terms allow use with credit to Remote OK and a link to its posting | Remote OK (remoteok.com API): the ~100 newest remote jobs worldwide, with full descriptions |
| `resumax_newgrad_tech` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | ResuMax new-grad-tech-jobs (GitHub): global new-grad SWE/data/security/infra/hardware roles, last 30 days, direct ATS links |
| `rubyonrails_jobs` | nothing | yes | `discovery_only` | a community job board with no reuse terms; only to find employer boards | Ruby on Rails job board RSS |
| `simplify_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | SimplifyJobs New-Grad-Positions (GitHub): curated new-grad SWE/data/quant/PM roles, daily |
| `speedyapply_ai_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | SpeedyApply 2027-AI-College-Jobs (GitHub): USA new-grad AI/ML roles, FAANG+/Quant/Other |
| `speedyapply_swe_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | SpeedyApply 2027-SWE-College-Jobs (GitHub): USA new-grad SWE roles, FAANG+/Quant/Other |
| `swejoblists_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | swejoblists.com 2027 new-grad list (GitHub mirror): up to 1,000 roles linking swejoblists pages (describe() adds the posting text and employer apply link); noi… |
| `tarive_ml_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | Tar-ive ML_Newgrad_2027 (GitHub): merged new-grad ML/DS/SWE-ML/quant roles in the U.S., hourly |
| `themuse` | THEMUSE_API_KEY | yes | `attribution` | Muse terms 2.2/3.3: show facts linking the Muse page with credit; never its descriptions | The Muse public jobs API: Entry Level and Internship postings of every kind across US employers |
| `usajobs` | USAJOBS_API_KEY, USAJOBS_EMAIL | yes | `attribution` | OPM's terms allow republishing USAJOBS public data unaltered, with credit to USAJOBS and its link, without implying endorsement | USAJOBS (OPM): US federal civilian jobs via the official search API; mostly U.S. citizens only |
| `vansh_newgrad2027` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | vanshb03/New-Grad-2027 (GitHub): curated 2026/2027 new-grad SWE/data/quant/PM roles, US/Canada/remote |
| `workopia_us_newgrad` | nothing | yes | `discovery_only` | an unlicensed or personal-use aggregator list; only to find employer boards | workopia/US-New-Grad-Internship-Jobs (GitHub): daily US graduate and entry-level tech/data roles |

### Company boards (one company per call; seeds in appa/feeds/seeds/boards.csv, more found from links)

| ATS | Example board | Seed boards | Full text | Public use | Why |
|---|---|---|---|---|---|
| `adp_workforce_now` | `89da4960-4d45-4b46-b7aa-5959c5f71827` | 63 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `ashby` | `ramp` | 103 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `avature` | `bloomberg` | 0 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `bamboohr` | `kiln` | 38 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `breezy` | `vagaro` | 30 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `comeet` | `team8:61.003` | 7 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `eightfold` | `netflix:netflix.com` | 10 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `factorial` | `careers` | 1 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `freshteam` | `talent360` | 0 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `gem_ats` | `linktree` | 0 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `greenhouse` | `figma` | 112 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `hibob` | `aerocloudsystems` | 13 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `hireology` | `hireology2` | 0 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `homerun` | `moneybird` | 0 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `icims` | `careers-gdms` | 0 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `jazzhr` | `snapsheet` | 168 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `jobscore` | `matrixspace` | 0 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `join_com` | `bexio` | 0 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `lever` | `palantir` | 21 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `lever_eu` | `quantinuum` | 5 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `manatal` | `manatal` | 0 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `oracle_hcm` | `eeho:us2:CX_45001` | 32 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `paylocity` | `e9d022bb-1790-488d-a784-e537639793d5` | 0 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `personio` | `1komma5grad` | 0 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `phenom` | `careers.mastercard.com:us:en` | 52 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `pinpoint` | `coforma` | 20 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `polymer` | `themis` | 1 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `radancy_talentbrew` | `jobs.intuit.com` | 12 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `recruitee` | `bunq` | 9 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `rippling` | `boom-supersonic` | 5 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `taleo` | `hdr:ex` | 11 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `teamtailor` | `career` | 7 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `trakstar_hire` | `zeitview` | 0 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `workable` | `tickpick` | 118 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `workday` | `salesforce:wd12:External_Career_Site` | 207 | per posting (describe) | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |
| `zoho_recruit` | `delsys` | 1 | in the list | `allowed` | an employer's own board on its ATS: show facts and link to the employer's posting |

<!-- END GENERATED -->
