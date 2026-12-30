# Matching jobs to a résumé: how it was chosen

Everything here was tried on appa's own jobs, without any outside API. The short version: comparing words **and** meaning
beats either one, a 23 MB model is enough for the meaning, and one line saying what the person wants helps more than any
bigger model.

## How it was tested (December 2026)

- **Jobs:** 30,308 different public postings, already limited to U.S. jobs for people starting out.
- **People:** 48 invented résumés in 8 fields, from line cook to embedded firmware. 17 want something narrow
  ("ML inference engineer", "power systems protection").
- **Grades:** AI graders read each suggested job next to the résumé and gave it 0 (wrong) to 3 (exactly right), without
  knowing which method suggested it: 3,591 grades. A second grader redid 200 of them: 90% the same, 98% the same
  on good or not good.
- **Score:** nDCG@10. 1.0 means the ten best jobs are on top in the right order. "Good" is the share of the top ten graded 2
  or 3; "wrong" is the share graded 0.

The grades are a model's judgement, not a hiring manager's, and 48 people is a small group: differences under about 0.03
are noise.

| What is compared | Score | Narrow wishes | Good | Wrong |
|---|---|---|---|---|
| **Words + small model, résumé + one line of what they want** (used) | **0.70** | 0.65 | 72% | 4% |
| Words + small model, that line only (used when there is no résumé) | 0.68 | 0.63 | 71% | 10% |
| Title search with three good searches per person (the search box) | 0.61 | 0.51 | 62% | 16% |
| Words + small model, résumé only (used when there is no line) | 0.56 | 0.54 | 63% | 7% |
| Words only, résumé only | 0.50 | 0.50 | 55% | 12% |
| Small model only, résumé only | 0.49 | 0.41 | 55% | 13% |

Is word search good enough? For someone who knows the job titles to type, mostly. It is weakest where titles say little: in
software it scored 0.39, and the method used scored 0.73.

### Also tried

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
   numbers; texts about the same thing get similar numbers. It runs on the CPU, in its 8-bit form.
3. **What the person wants** is compared with the job's title and with its numbers. A level ("entry level nurse") counts a
   little, never more than the job itself, as every job here is for people starting out.

Each part is put on the same scale and added (`appa/match/board.py`):

| | words | meaning | title | wish by meaning |
|---|---|---|---|---|
| résumé and wish | ¼ | ¼ | ¼ | ¼ |
| résumé only | ½ | ½ | | |
| wish only | ¼ | | ½ | ¼ |

A job the model hasn't read yet goes by its words. Copies of a posting in other cities show as one.

## Is every job embedded over and over?

No. A posting is read once, when its text arrives, and again only if the text changes. Its numbers are kept until the job
closes. A new job doesn't touch the old ones, and a new résumé only needs the résumé read.

Measured on a laptop core: 0.4 ms a posting for the words, about 15 ms for the model, 19 ms to read a résumé and 27 ms to
score 30,000 jobs. The server's core is 5 to 8 times slower, so a day's 2,000 new jobs should take it a few minutes, and
a match under a second.

## What happens to a résumé

The file is read in the browser (`web/src/resume.ts`). What looks like the name, contact details, schools, places and
dates is taken out there, once, when a file is read or a text is pasted. The box then shows exactly what will be sent. The
name is found from the person's own email address or profile link ("mlopez"), or else from the first line. On all 48
invented résumés no name or contact line was left, and taking them out didn't change the score. The cleaning is by rule,
so it can miss something in an unusual layout; that is why the text is shown and the page asks the person to check it.

The server uses the text to make the list and never writes it to the database, a file or a log. For the next page of the
list it keeps what it worked out in memory, under a hash, for at most 5 minutes: the text's separate words and how often
each is used, the model's numbers, and the list of jobs.
