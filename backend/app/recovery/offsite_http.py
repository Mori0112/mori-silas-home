"""Bounded requests session injected through b2sdk.v3.B2HttpApiConfig.

This is an SDK transport guard, not a B2 protocol implementation. The SDK
retains authorization, retries, multipart planning and response parsing.
"""
from __future__ import annotations

from collections.abc import Iterator
import time

import requests

from .contracts import MAX_ENCRYPTED_ARTIFACT_BYTES


MAX_API_RESPONSE_BYTES = 4 * 1024 * 1024
TRANSFER_CHUNK_BYTES = 64 * 1024


class TransportBoundaryError(RuntimeError):
    """Sanitized boundary failure; never includes provider bodies or credentials."""


def _reject_redirect_response(response: requests.Response, **kwargs) -> None:
    # Requests prepares Response.next even with allow_redirects=False, consuming
    # resp.content first. Its public response hook runs BEFORE that machinery.
    if 300 <= response.status_code < 400:
        response.close()
        raise TransportBoundaryError("HTTP redirects are unsupported.")


class _BoundedResponse:
    def __init__(self, response: requests.Response, maximum: int, deadline=None) -> None:
        self._response = response
        self._maximum = maximum
        self._body: bytes | None = None
        self._deadline = deadline
        encoding = response.headers.get("Content-Encoding", "identity")
        if encoding.lower() not in ("", "identity"):
            response.close()
            raise TransportBoundaryError("Encoded HTTP response is unsupported.")
        length = response.headers.get("Content-Length")
        if length is not None:
            if not length.isascii() or not length.isdecimal() or len(length) > 20:
                response.close()
                raise TransportBoundaryError("Invalid HTTP response length.")
            if int(length) > maximum:
                response.close()
                raise TransportBoundaryError("HTTP response exceeds its byte ceiling.")

    def __getattr__(self, name: str):
        return getattr(self._response, name)

    @property
    def content(self) -> bytes:
        # No SDK .content/JSON access reaches requests' unbounded buffering.
        if self._body is None:
            if self._maximum > MAX_API_RESPONSE_BYTES:
                raise TransportBoundaryError("Artifact buffering is forbidden.")
            try:
                self._body = b"".join(self.iter_content(TRANSFER_CHUNK_BYTES))
            finally:
                self.close()
        return self._body

    def iter_content(self, chunk_size=TRANSFER_CHUNK_BYTES, decode_unicode=False) -> Iterator[bytes]:
        if decode_unicode:
            raise TransportBoundaryError("Text streaming is unsupported.")
        total = 0
        try:
            # requests' public raw stream allows the last read to be bounded
            # to remaining+1, rather than consuming an extra full chunk.
            while chunk := self._response.raw.read(
                min(TRANSFER_CHUNK_BYTES, self._maximum - total + 1)
            ):
                if self._deadline is not None and time.monotonic() >= self._deadline:
                    raise TransportBoundaryError('Restore deadline reached.')
                total += len(chunk)
                if total > self._maximum:
                    raise TransportBoundaryError("HTTP response exceeds its byte ceiling.")
                yield chunk
        except BaseException:
            self._response.close()
            raise

    def close(self) -> None:
        self._response.close()


class BoundedSdkSession(requests.Session):
    """Public SDK session-factory hook; bounds successes AND error bodies.

    Always ask requests to stream before it buffers any response. For control
    responses, complete the bounded read before handing it to SDK JSON parsing.
    Streamed downloads keep a global ceiling; the caller also bounds its sink
    to the particular object and expected size. No automatic redirects.
    """

    def __init__(self) -> None:
        super().__init__()
        self._responses: list[_BoundedResponse] = []
        self.download_limit = MAX_ENCRYPTED_ARTIFACT_BYTES
        # Used only by the supervised restore worker. Parent process reaping
        # bounds blocking reads/retry sleeps; this guard prevents late dispatch.
        self.deadline = None

    def close_responses(self) -> None:
        for response in self._responses:
            response.close()
        self._responses.clear()

    def close(self) -> None:
        self.close_responses()
        super().close()

    def request(self, method, url, **kwargs):
        if self.deadline is not None and time.monotonic() >= self.deadline:
            raise TransportBoundaryError('Restore deadline reached.')
        requested_stream = kwargs.get("stream", False)
        kwargs["stream"] = True
        kwargs["allow_redirects"] = False
        kwargs["headers"] = {**kwargs.get("headers", {}), "Accept-Encoding": "identity"}
        hooks = dict(kwargs.get("hooks") or {})
        response_hooks = hooks.get("response") or self.hooks.get("response", [])
        if callable(response_hooks):
            response_hooks = [response_hooks]
        hooks["response"] = [_reject_redirect_response, *response_hooks]
        kwargs["hooks"] = hooks
        response = super().request(method, url, **kwargs)
        maximum = (
            self.download_limit
            if requested_stream and response.status_code in (200, 206)
            else MAX_API_RESPONSE_BYTES
        )
        bounded = _BoundedResponse(response, maximum, self.deadline)
        if not requested_stream or response.status_code not in (200, 206):
            bounded.content
        else:
            self._responses.append(bounded)
        return bounded
