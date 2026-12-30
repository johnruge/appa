"""Which jobs fit a résumé. Three things are added up for each job:

- words: the words the résumé and the whole posting share, rare ones counting most (BM25). words.py
- meaning: how close the résumé is to the posting's main points for a small language model that runs on our own
  server, so "inference engineering" is near "LLM serving". model.py
- the title: how much of what the person says they want ("ML inference engineer") is in the job's title.

The poller writes one small row per job when its text arrives (job_match): hashed words and 256 numbers, never the
text. The website keeps those rows in memory and scores them all in a fraction of a second (board.py). Without the
model's files everything still works, from words and titles alone.

How it was chosen is in docs/matching.md.
"""
