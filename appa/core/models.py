from __future__ import annotations

from pydantic import BaseModel

from appa.core.jobid import resolve_key, url_key


class Job(BaseModel):
    """A normalized job posting, whatever source it came from."""

    company: str
    title: str
    url: str
    location: str = ""
    description: str = ""
    ats: str = "unknown"  # greenhouse | lever | ashby | unknown
    ats_job_id: str | None = None
    source: str = "manual"  # manual | poll | screenshot | email
    posting_id: str | None = None  # a job ID not visible in the link (page data, AI, you)
    posting_id_source: str | None = None  # page:json-ld | page:canonical | ai | provided | notes

    @property
    def key(self) -> str:
        """Stable identity for dedupe across runs: the job ID (from the link, or found on the
        page), else the link itself."""
        return resolve_key(self.url, self.posting_id, self.company) or url_key(self.url)
