"""Lightweight stand-ins for httpx so discovery and Groq-evaluation
tests never hit the network. Deliberately minimal rather than pulling
in a mocking library - callers only ever use `client.get(...)` or
`client.post(...)`, so that's all that needs faking.
"""

import httpx


class FakeResponse:
    def __init__(
        self,
        status_code: int,
        json_data=None,
        text: str | None = None,
        headers: dict | None = None,
        url: str | None = None,
    ):
        self.status_code = status_code
        self._json_data = json_data
        self.text = text
        self.headers = headers or {}
        self.url = url

    def json(self):
        if self._json_data is None:
            raise ValueError("No JSON configured for this fake response")
        return self._json_data

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("GET", "https://example.test")
            response = httpx.Response(self.status_code, request=request)
            raise httpx.HTTPStatusError(
                f"status {self.status_code}", request=request, response=response
            )


class FakeAsyncClient:
    """`responses` maps a URL substring to a FakeResponse or an
    Exception instance to raise (simulating a timeout/connection
    error)."""

    def __init__(self, responses: dict):
        self.responses = responses
        self.calls: list[str] = []
        self.last_json_body: dict | None = None

    async def get(self, url: str, timeout: float | None = None, **kwargs):
        return self._respond(url)

    async def post(self, url: str, json=None, headers=None, timeout: float | None = None):
        self.last_json_body = json
        return self._respond(url)

    def _respond(self, url: str):
        self.calls.append(url)
        for key, value in self.responses.items():
            if key in url:
                if isinstance(value, Exception):
                    raise value
                if value.url is None:
                    value.url = url
                return value
        raise AssertionError(f"No fake response configured for URL: {url}")
