# Matching jobs to a résumé: how it was chosen

Everything here was tried on appa's own jobs, without any outside API. The short version: what a job is **called** says
more than what its text mentions, comparing **words and meaning** beats either one, and a 23 MB model is enough for the
meaning.

## How it was tested (30 December 2026)

- **Jobs:** the live board, 53,514 U.S. postings for people starting out, 34,076 different ones.
- **People:** 68 invented résumés in 8 fields, from line cook to embedded firmware. 20 of them were written to mislead: an
  engineer whose projects used HubSpot, a cook who also did the ordering.
- **Grades:** AI graders read each suggested job next to the résumé and gave it 0 (wrong) to 3 (exactly right), without
  knowing which method suggested it: 3,781 grades, so that every job in every top ten below has one, unless it says
  otherwise. A second grader redid 259 of them: 91% the same, 95% the same on good or not good.
- **Score:** nDCG@10. 1.0 means the ten best jobs are on top in the right order. "Exactly right" and "wrong" are the
  shares of the top ten graded 3 and 0.

The grades are a model's judgement, not a hiring manager's, and 68 people is a small group: differences under about 0.03
are noise.

| | Score | Software only | Misleading résumés | Exactly right | Wrong |
|---|---|---|---|---|---|
| **Résumé only** (used) | **0.73** | 0.87 | 0.80 | 53% | 5% |
| The first version: half words, half meaning | 0.67 | 0.78 | 0.73 | 45% | 7% |
| Meaning only (a vector search) | 0.58 | 0.65 | 0.67 | 39% | 16% |
| **Résumé and wish** (used) | **0.82** | 0.86 | 0.87 | 61% | 4% |
| The first version | 0.79 | 0.84 | 0.84 | 59% | 4% |
| **Wish only** (used) | **0.78** | 0.79 | 0.81 | 56% | 7% |
| The first version (79 of its jobs have no grade) | 0.72 | 0.72 | 0.76 | 51% | 17% |

These are for the board's usual view, new grad and entry level. With every level shown, a résumé alone went from 0.58 to
0.68. The new way was better for 46 of the 68 people and worse for 20.

**Is a vector search better?** Not alone: it is the weakest of the three. It knows that a text is about engineering, and
not which of two engineering jobs fits. It is also not faster: comparing all jobs takes a few hundredths of a second
either way. It does help as one part of the score, and most when it compares the résumé with the job's title.

### Also tried

An earlier round, with 48 of these people and 30,308 jobs, compared the building blocks:

| | Result |
|---|---|
| Other and bigger models for meaning (bge-small, arctic-m, leaf-mt, polaris) with words | no better |
| A 1.3 MB model (shimmer) with words | 0.04 lower than the 23 MB one |
| ColBERT, or a model of job titles (JobBERT), added on top | +0.013 each, for much more work per job |
| A reranker that reads résumé and job together | +0.02 for the best one, and seconds per person on the server |
| Older methods: TF-IDF, LSA | about the same as counting words |
| Phrases, a stronger stemmer, removing company boilerplate, 768 numbers per job instead of 256 | no difference that could be measured, so they are left out |

## How it works

1. **Words** (`appa/match/words.py`): each posting's words, cut to their stems and counted. Rare words count most (BM25).
2. **Meaning** (`appa/match/model.py`): [mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir) turns a posting into 256
   numbers, and its title alone into another 256; texts about the same thing get similar numbers. It runs on the CPU, in
   its 8-bit form, and reads the first 256 tokens of a résumé (512 were no better and took twice as long).
3. **What the best matches are called:** a first look finds the 30 most likely jobs. The words many of their titles share
   say what kind of job this person does, and every job gets points for having them. One tool named on a résumé can bring
   a few odd jobs into those 30, but they don't share a title with the rest.
4. **What the person wants** (`appa/match/wish.py`) is compared with the job's title and with its numbers. "ML engineer at a
   small company in Chicago, remote is fine, no sales" is read as "ML engineer". Place, pay, workplace and visas have
   filters, so those words are passed over, and what someone says no to isn't searched for (it hides
   nothing either: a "no" that was misread would cost them the jobs they came for). Said in such a sentence, the 68
   people's wishes gave the same top ten as the bare job title. A level
   ("entry level nurse") counts a little, never more than the job itself, as every job here is for people starting out.

Each part is put on the same scale and added (`appa/match/board.py`):

| | words | meaning | title by meaning | like the best matches' titles | wish: title | wish: meaning | wish: title by meaning |
|---|---|---|---|---|---|---|---|
| first look | .25 | .25 | .50 | | | | |
| résumé only | .20 | .10 | .35 | .35 | | | |
| résumé and wish | .08 | .04 | .14 | .14 | .20 | .20 | .20 |
| wish only | | | | | .25 | .50 | .25 |

Then the level: a job that says it is for new graduates gets .05 more, one that gives no level or asks for 3+ years .05
less, and an internship .1 less. That only matters when several levels are shown together.

A job the model hasn't read yet goes by its words. Copies of a posting in other cities show as one.

## Is every job embedded over and over?

No. A posting is read once, when its text arrives, and again only if the text changes. Its numbers are kept until the job
closes. A new job doesn't touch the old ones, and a new résumé only needs the résumé read.

Measured on a laptop: about 15 ms a posting for the model, 17 ms to read a résumé and 20 ms to score 50,000 jobs. The
server's core is 5 to 8 times slower, so a day's 2,000 new jobs should take it a few minutes, and a match under a second.

## Why the first match used to be slow

The website keeps every job's words and numbers in memory. When nobody had matched for a while, the server moved most of
that to disk to make room, and the next person waited while it was read back: 3.5 seconds, measured on 30 December. The
model reading new jobs could also take the only processor core while someone waited. Now (`compose.yaml`) nothing of the
website or the database may be moved to disk, and both come well before the poller when the processor is busy.

## What happens to a résumé

The file is read in the browser (`web/src/resume.ts`) and never sent. What looks like the name, contact details, schools,
places and dates is taken out there; the rest of the text is sent. The name is found from the person's own email address
or profile link ("mlopez"), or else from the first line. On all invented résumés no name or contact line was left, and
in the earlier round taking them out didn't change the score. The cleaning is by rule, so it can miss something in an unusual layout; the About
page says so.

The server uses the text to make the list and never writes it to the database, a file or a log. For the next page of the
list it keeps what it worked out in memory, under a hash, for at most 5 minutes: the text's separate words and how often
each is used, the model's numbers, and the list of jobs.
