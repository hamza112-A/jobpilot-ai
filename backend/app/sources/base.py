from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

import httpx

from app.discovery.eligibility import RemoteEligibility


@dataclass(frozen=True)
class RawJobPosting:
    """A job posting as fetched from a source, before filtering/persistence.

    posted_at is None whenever the source does not provide a reliable
    original-publish date for the posting. It is never guessed or
    backfilled with, e.g., the time of the fetch.

    eligibility is computed by the adapter from whatever location
    signal that provider actually gives (see app.discovery.eligibility)
    - never defaulted to worldwide just because the word "Remote"
    appears somewhere in `location`.
    """

    external_id: str
    title: str
    company: str
    location: str | None
    description: str | None
    url: str
    posted_at: datetime | None
    eligibility: RemoteEligibility


class BaseJobSourceAdapter(ABC):
    """Common interface for a job-board adapter.

    Each adapter wraps exactly one source's public API and knows how to
    turn its native response shape into a list of RawJobPosting objects.
    Adapters only ever call a documented, unauthenticated public
    endpoint - they never log in, never submit anything, and never
    touch a page that disallows automated access.
    """

    provider: str

    def __init__(self, identifier: str, company_name: str) -> None:
        self.identifier = identifier
        self.company_name = company_name

    @abstractmethod
    async def fetch(self, client: httpx.AsyncClient) -> list[RawJobPosting]:
        """Fetch and normalize this source's current postings.

        Must raise on a network, HTTP, or parsing failure rather than
        returning a partial or invented result - the caller is
        responsible for catching and recording the failure so that one
        source's problem never aborts the whole discovery run.
        """
        raise NotImplementedError
