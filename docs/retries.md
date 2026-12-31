# When appa backs off, and when it tries again

One set of rules for every site, in `appa/poller/limits.py` (sites) and `appa/poller/run.py` (boards). The numbers are in `appa/poller/config.py`.

| What happened | What appa does | When it asks again |
| --- | --- | --- |
| Nothing special | Requests to one site are 0.5 to 3 seconds apart | Each board every 6 hours |
| "Too many requests" (429), or two 403s in one read | Leaves the site alone | After 10 minutes, then 20, 40 and so on, up to a day. Later if the site says so (Retry-After), up to 6 hours |
| A second refusal before a whole day without one | Gives the site an allowance: four fifths of what it had accepted in an hour | Stops by itself when the allowance is used, and goes on in the next hour |
| An allowance used in full, without a refusal | Raises it by a quarter | |
| A day without a refusal | Forgets the refusals in a row | |
| A week without a refusal | Forgets the allowance | |
| A browser check | Leaves the site alone, and never tries to get past it | After 10 minutes, doubling up to a day, with one request |
| Timeout or server error (5xx) | Tries again twice, after 2 and 8 seconds | Then as below |
| A board that fails for its own reason (gone, unreadable, refused) | Counts a failure | After 6 hours, 12, then every 24. After 10 failures in a row, once a week |

- **A refused site never makes its boards count as failing.** They wait for the site and are read when it allows it.
- **Companies on Eightfold** take turns together, because Eightfold refused them together. "Too many requests" pauses only the company that said it. Two 403s pause all of them.
- **Pages read before a refusal are kept** on Workday and Eightfold. Such a read is not complete, so it never closes a job.
- **Workday's 403 for a job that was taken down** is an answer about that job, not a refusal.

`deploy/report.sh` lists every site that refused appa in the last week, its allowance, and when it is asked again.
