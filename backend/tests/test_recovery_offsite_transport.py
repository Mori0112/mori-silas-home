from __future__ import annotations

import asyncio
import copy
import hashlib
import io
import json
import logging
import tempfile
import types
import unittest
from dataclasses import replace
from email.utils import formatdate
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlparse

import requests
from b2sdk.v3 import B2Api, B2Http, B2HttpApiConfig, Bucket, InMemoryCache

from app.recovery.offsite_contracts import OffsiteContractError
from app.recovery.offsite_http import BoundedSdkSession, MAX_API_RESPONSE_BYTES, TransportBoundaryError
from app.recovery.offsite_transport import (
    B2Credentials, B2Deployment, B2RestoreTransport, B2Uploader, CAPABILITIES,
    DispatchEvidence, MAX_ENCRYPTED_ARTIFACT_BYTES, Role, UploadFailure,
    VersionCursor, object_size_limit,
    _file_stamp,
)


CONFIG = B2Deployment("account-id", "bucket-id", "home-test-bucket", "sha256:" + "a" * 64)
ROOT = "home-recovery-b2-v1/123e4567-e89b-42d3-a456-426614174000/"
NAME = ROOT + "artifact"


class Body(io.BytesIO):
    """Response body preserving byte-count observation after SDK close."""
    def close(self):
        self.was_closed = True

    def release_conn(self):
        self.was_closed = True
        self.connection_released = True


class ProviderAdapter(requests.adapters.BaseAdapter):
    """Only replace the socket boundary; keep Requests Session/send/hooks real."""
    def __init__(self, responder):
        self.responder = responder
        self.calls = 0

    def send(self, request, **kwargs):
        self.calls += 1
        assert kwargs["stream"] is True
        assert kwargs["verify"] is True
        result = self.responder(
            request.method, request.url, headers=request.headers,
            data=request.body, stream=True, allow_redirects=False,
        )
        result.request = request
        return result

    def close(self):
        pass


def response(body: bytes, *, headers=None, status=200, url="https://api.example.test/test"):
    result = requests.Response()
    result.status_code = status
    result.url = url
    result.headers.update({"Date": formatdate(usegmt=True), "Content-Length": str(len(body))})
    result.headers.update(headers or {})
    result.raw = Body(body)
    result.request = requests.Request("GET", url).prepare()
    return result


class Provider:
    """Instrumented HTTP boundary; actual SDK authorization/planning/parsing."""
    def __init__(self, role=Role.UPLOADER):
        self.role = role
        self.allowed = {"buckets": [{"id": CONFIG.bucket_id, "name": CONFIG.bucket_name}],
                        "capabilities": sorted(CAPABILITIES[role]), "namePrefix": CONFIG.prefix}
        self.account = CONFIG.account_id
        self.calls = []
        self.pages = []
        self.data = b"controlled ciphertext"
        self.uploaded = b""
        self.file_name = NAME
        self.minimum_part_size = 5_000_000
        self.response_mutation = lambda value: value
        self.download_mutation = lambda value: value
        self.upload_error = None
        self.last_response = None

    def version(self, *, action="upload", file_id="exact-id", name=NAME, data=None):
        data = self.data if data is None else data
        return {"fileId": file_id, "fileName": name, "action": action,
                "contentLength": len(data), "contentSha1": hashlib.sha1(data).hexdigest(),
                "contentType": "application/octet-stream", "fileInfo": {},
                "accountId": self.account, "bucketId": CONFIG.bucket_id,
                "uploadTimestamp": 1700000000000,
                "legalHold": {"isClientAuthorizedToRead": False, "value": None},
                "fileRetention": {"isClientAuthorizedToRead": True,
                                  "value": {"mode": "governance", "retainUntilTimestamp": 1800000000000}}}

    def request(self, method, url, **kwargs):
        assert kwargs["stream"] is True, "requests must never pre-buffer a response"
        assert kwargs["allow_redirects"] is False
        op = urlparse(url).path.rsplit("/", 1)[-1]
        headers = kwargs.get("headers", {})
        payload = kwargs.get("data")
        params = json.loads(payload) if isinstance(payload, bytes) else None
        self.calls.append((op, params, dict(headers)))
        if "list_buckets" in op:
            raise AssertionError("FORBIDDEN list_buckets fallback")
        if op == "b2_authorize_account":
            value = {"accountId": self.account, "authorizationToken": "test-only-auth-token",
                     "apiInfo": {"storageApi": {"allowed": copy.deepcopy(self.allowed),
                     "apiUrl": "https://api.example.test", "downloadUrl": "https://download.example.test",
                     "s3ApiUrl": "https://s3.example.test", "absoluteMinimumPartSize": self.minimum_part_size,
                     "recommendedPartSize": self.minimum_part_size}}}
        elif op == "b2_get_upload_url":
            value = {"bucketId": CONFIG.bucket_id, "uploadUrl": "https://upload.example.test/upload",
                     "authorizationToken": "test-only-upload-token"}
        elif op == "upload":
            if self.upload_error:
                raise self.upload_error
            self.uploaded = payload.read()
            value = self.response_mutation(self.version(name=unquote(headers["X-Bz-File-Name"]), data=self.uploaded))
        elif op == "b2_start_large_file":
            self.file_name = params["fileName"]
            value = self.version(action="start", name=self.file_name, data=b"")
        elif op == "b2_get_upload_part_url":
            value = {"fileId": "exact-id", "uploadUrl": "https://upload.example.test/part",
                     "authorizationToken": "test-only-part-token"}
        elif op == "part":
            data = payload.read()
            value = {"fileId": "exact-id", "partNumber": int(headers["X-Bz-Part-Number"]),
                     "contentLength": len(data), "contentSha1": hashlib.sha1(data).hexdigest(),
                     "uploadTimestamp": 1700000000000}
        elif op == "b2_finish_large_file":
            value = self.version(name=self.file_name)
        elif op == "b2_list_file_versions":
            value = self.pages.pop(0)
        elif op == "b2_get_file_info":
            value = self.response_mutation(self.version())
        elif op == "b2_download_file_by_id":
            result = response(self.data, url=url, headers={
                "x-bz-file-id": "exact-id", "x-bz-file-name": NAME,
                "Content-Type": "application/octet-stream",
                "x-bz-content-sha1": hashlib.sha1(self.data).hexdigest(),
                "x-bz-upload-timestamp": "1700000000000"})
            self.last_response = self.download_mutation(result)
            return self.last_response
        else:
            raise AssertionError("Unexpected SDK endpoint: " + op)
        self.last_response = response(json.dumps(value).encode(), url=url)
        return self.last_response


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "ciphertext"
        self.path.write_bytes(b"controlled ciphertext")

    def connect(self, provider, role=None):
        role = role or provider.role
        http = patch.object(BoundedSdkSession, "get_adapter", return_value=ProviderAdapter(provider.request))
        http.start()
        self.addCleanup(http.stop)
        forbidden = patch.object(B2Api, "list_buckets", side_effect=AssertionError("fallback"))
        forbidden.start()
        self.addCleanup(forbidden.stop)
        constructor = B2Uploader if role is Role.UPLOADER else B2RestoreTransport
        client = constructor(CONFIG, B2Credentials(role, "throwaway-key-id", "throwaway-secret"))
        self.addCleanup(client.close)
        return client

    def upload(self, client, **changes):
        args = {"object_name": NAME, "size_bytes": self.path.stat().st_size,
                "sha256": hashlib.sha256(self.path.read_bytes()).hexdigest()}
        args.update(changes)
        return client.upload_file(self.path, **args)

    def test_exact_roles_isolated_memory_and_no_bucket_fallback(self):
        uploader = self.connect(Provider())
        restore = self.connect(Provider(Role.RESTORE))
        self.assertIsNot(uploader._account, restore._account)
        self.assertIsNot(uploader._cache, restore._cache)
        self.assertIsNot(uploader._api, restore._api)
        self.assertIsNot(uploader._http, restore._http)
        for client in (uploader, restore):
            client._check_scope()
            self.assertEqual(set(client._account.get_allowed()["capabilities"]), CAPABILITIES[client._role])

    def test_broader_missing_duplicate_and_cross_role_capabilities_rejected(self):
        for role in Role:
            for caps in ([], ["writeFiles", "listBuckets"], list(CAPABILITIES[Role.RESTORE if role is Role.UPLOADER else Role.UPLOADER]), list(CAPABILITIES[role]) + ["deleteFiles"], list(CAPABILITIES[role]) * 2):
                with self.subTest(role=role, caps=caps):
                    provider = Provider(role)
                    provider.allowed["capabilities"] = caps
                    with self.assertRaises(TransportBoundaryError):
                        self.connect(provider)

    def test_account_bucket_prefix_and_unrestricted_keys_rejected(self):
        for mutation in (
            lambda p: setattr(p, "account", "other"),
            lambda p: p.allowed.update(buckets=None),
            lambda p: p.allowed.update(buckets=[]),
            lambda p: p.allowed.update(buckets=[{"id": "other", "name": CONFIG.bucket_name}]),
            lambda p: p.allowed.update(buckets=[{"id": CONFIG.bucket_id, "name": "other-name"}]),
            lambda p: p.allowed.update(buckets=p.allowed["buckets"] * 2),
            lambda p: p.allowed.update(namePrefix=None),
            lambda p: p.allowed.update(namePrefix="home-recovery-"),
        ):
            for role in Role:
                provider = Provider(role)
                mutation(provider)
                with self.assertRaises(TransportBoundaryError):
                    self.connect(provider)

    def test_wrong_role_input_rejected_before_authorization(self):
        with patch.object(B2Api, "authorize_account") as authorize:
            for constructor, role in ((B2Uploader, Role.RESTORE), (B2RestoreTransport, Role.UPLOADER)):
                with self.assertRaises(TransportBoundaryError):
                    constructor(CONFIG, B2Credentials(role, "test-id", "test-secret"))
            authorize.assert_not_called()

    def test_cache_missing_or_mismatch_rejected_without_fallback(self):
        for role in Role:
            with patch.object(InMemoryCache, "get_bucket_id_or_none_from_bucket_name", return_value="wrong"):
                with self.assertRaises(TransportBoundaryError):
                    self.connect(Provider(role))
        client = self.connect(Provider())
        client._cache.clear()
        with self.assertRaises(UploadFailure) as failure:
            self.upload(client)
        self.assertEqual(failure.exception.evidence, DispatchEvidence.NOT_DISPATCHED)

    def test_authorization_renewal_cannot_broaden_role(self):
        provider = Provider()
        client = self.connect(provider)
        provider.allowed["capabilities"].append("readFiles")
        with self.assertRaises(TransportBoundaryError):
            client._api.authorize_account("throwaway-key-id", "throwaway-secret")
        self.assertEqual(client._account.get_allowed()["capabilities"], ["writeFiles"])

    def test_credential_repr_errors_and_debug_logs_do_not_expose_secrets(self):
        secret = "throwaway-secret"
        self.assertNotIn(secret, repr(B2Credentials(Role.UPLOADER, "throwaway-key-id", secret)))
        with self.assertLogs(level=logging.DEBUG) as logs:
            client = self.connect(Provider())
            self.upload(client)
        text = "\n".join(logs.output)
        for value in (secret, "test-only-auth-token", "test-only-upload-token"):
            self.assertNotIn(value, text)

    def test_deployment_exact_constants_and_opaque_identifiers(self):
        for changes in ({"provider": "s3"}, {"realm": "dev"}, {"prefix": "other/"}, {"retention_policy": "none"}, {"account_id": "a\n"}, {"bucket_id": "x" * 257}, {"signer_key_fingerprint": "self-trusted"}):
            with self.assertRaises((TransportBoundaryError, OffsiteContractError)):
                replace(CONFIG, **changes)

    def test_upload_metadata_and_acknowledgement_are_only_provider_facts(self):
        provider = Provider()
        client = self.connect(provider)
        ack = self.upload(client)
        self.assertEqual((ack.file_id, ack.object_name, ack.size_bytes, ack.action), ("exact-id", NAME, len(provider.data), "upload"))
        self.assertEqual(provider.uploaded, provider.data)
        headers = next(headers for op, _, headers in provider.calls if op == "upload")
        self.assertEqual(headers["Content-Type"], "application/octet-stream")
        self.assertFalse(any(key.lower().startswith("x-bz-info-") for key in headers))
        for absent in ("sha256", "verified", "retention", "hide_file", "delete_file_version", "cancel_large_file", "download_version", "list_version_page"):
            self.assertFalse(hasattr(ack if absent in ("sha256", "verified", "retention") else client, absent))

    def test_pre_dispatch_failures_are_typed_and_do_not_upload(self):
        provider = Provider()
        client = self.connect(provider)
        for changes in ({"object_name": "latest.age"}, {"object_name": ROOT + "artifact/extra"}, {"object_name": ROOT.upper() + "artifact"}, {"sha256": "0" * 64}, {"size_bytes": True}, {"size_bytes": MAX_ENCRYPTED_ARTIFACT_BYTES + 1}):
            with self.assertRaises(UploadFailure) as failure:
                self.upload(client, **changes)
            self.assertEqual(failure.exception.evidence, DispatchEvidence.NOT_DISPATCHED)
        self.assertEqual([op for op, _, _ in provider.calls], ["b2_authorize_account"])

    def test_sdk_handoff_timeout_cancellation_and_invalid_ack_are_unknown(self):
        client = self.connect(Provider())
        for error in (TimeoutError(), requests.ConnectionError(), KeyboardInterrupt(), asyncio.CancelledError(), RuntimeError("throwaway-secret")):
            with patch.object(Bucket, "upload_local_file", side_effect=error):
                with self.assertRaises(UploadFailure) as failure:
                    self.upload(client)
                self.assertEqual(failure.exception.evidence, DispatchEvidence.RESULT_UNKNOWN)
                self.assertNotIn("throwaway-secret", str(failure.exception))
        provider = Provider()
        provider.response_mutation = lambda value: {**value, "fileName": ROOT + "receipt"}
        client = self.connect(provider)
        with self.assertRaises(UploadFailure) as failure:
            self.upload(client)
        self.assertEqual(failure.exception.evidence, DispatchEvidence.RESULT_UNKNOWN)

    def test_actual_sdk_multipart_write_only_full_upload_no_resume(self):
        provider = Provider()
        # Tiny fake provider part limits exercise the REAL SDK planner/executor.
        # This is not real B2 >5GB acceptance.
        provider.minimum_part_size = 5
        client = self.connect(provider)
        self.upload(client)
        ops = [op for op, _, _ in provider.calls]
        self.assertIn("b2_start_large_file", ops)
        self.assertIn("b2_finish_large_file", ops)
        self.assertGreater(ops.count("part"), 1)
        self.assertFalse(any("list" in op or "cancel" in op or "copy" in op for op in ops))
        start = next(params for op, params, _ in provider.calls if op == "b2_start_large_file")
        self.assertEqual(start["contentType"], "application/octet-stream")
        self.assertLessEqual(set(start["fileInfo"]), {"large_file_sha1", "plan_id"})
        self.assertNotIn("customUploadTimestamp", start)
        self.assertEqual(object_size_limit(NAME), 8_624_603_136)
        self.assertGreater(object_size_limit(NAME), 5_000_000_000)

    def test_sdk_concurrency_is_explicitly_bounded(self):
        with patch("app.recovery.offsite_transport.B2Api", wraps=B2Api) as factory:
            self.connect(Provider())
        self.assertEqual(factory.call_args.kwargs["max_upload_workers"], 2)
        self.assertEqual(factory.call_args.kwargs["max_download_streams_per_file"], 1)
        self.assertEqual(factory.call_args.kwargs["max_download_workers"], 1)

    def test_version_page_keeps_hide_and_all_versions_and_both_cursors(self):
        provider = Provider(Role.RESTORE)
        provider.pages = [{"files": [provider.version(action="hide"), provider.version(file_id="older")],
                           "nextFileName": NAME, "nextFileId": "older"},
                          {"files": [], "nextFileName": None, "nextFileId": None}]
        client = self.connect(provider)
        page = client.list_version_page()
        self.assertEqual([v.action for v in page.versions], ["hide", "upload"])
        self.assertEqual(page.next_cursor, VersionCursor(NAME, "older"))
        client.list_version_page(page.next_cursor)
        calls = [params for op, params, _ in provider.calls if op == "b2_list_file_versions"]
        self.assertEqual(calls[0]["maxFileCount"], 100)
        self.assertEqual(calls[0]["prefix"], CONFIG.prefix)
        self.assertEqual(calls[1]["startFileName"], NAME)
        self.assertEqual(calls[1]["startFileId"], "older")
        self.assertFalse(any(op == "b2_list_file_names" for op, _, _ in provider.calls))

    def test_excess_page_and_foreign_or_repeated_cursor_rejected(self):
        provider = Provider(Role.RESTORE)
        client = self.connect(provider)
        for page, cursor in (({"files": [provider.version()] * 101}, None),
                             ({"files": [], "nextFileName": "other", "nextFileId": "id"}, None),
                             ({"files": [], "nextFileName": NAME, "nextFileId": "id"}, VersionCursor(NAME, "id"))):
            provider.pages = [page]
            with self.assertRaises(TransportBoundaryError):
                client.list_version_page(cursor)

    def test_utf8_rows_and_cursor_preserve_the_real_sdk_page(self):
        provider = Provider(Role.RESTORE)
        unrelated = CONFIG.prefix + "!无关"
        next_name = CONFIG.prefix + "下一页"
        provider.pages = [
            {"files": [provider.version(name=unrelated), provider.version()],
             "nextFileName": next_name, "nextFileId": "next-id"},
            {"files": [provider.version(name=next_name, file_id="next-id")],
             "nextFileName": None, "nextFileId": None},
        ]
        client = self.connect(provider)
        page = client.list_version_page()
        self.assertEqual([v.object_name for v in page.versions], [unrelated, NAME])
        self.assertEqual(page.next_cursor, VersionCursor(next_name, "next-id"))
        last = client.list_version_page(page.next_cursor)
        self.assertEqual(last.versions[0].object_name, next_name)
        self.assertIsNone(last.next_cursor)
        calls = [params for op, params, _ in provider.calls if op == "b2_list_file_versions"]
        self.assertEqual(calls[1]["startFileName"], next_name)
        self.assertEqual(calls[1]["startFileId"], "next-id")

    def test_oversized_enumeration_metadata_is_observation_not_download_authority(self):
        provider = Provider(Role.RESTORE)
        oversized = {**provider.version(name=CONFIG.prefix + "!unrelated"),
                     "contentLength": MAX_ENCRYPTED_ARTIFACT_BYTES + 1}
        provider.pages = [{"files": [oversized, provider.version()],
                           "nextFileName": None, "nextFileId": None}]
        client = self.connect(provider)
        page = client.list_version_page()
        self.assertEqual(len(page.versions), 2)
        self.assertEqual(page.versions[0].size_bytes, MAX_ENCRYPTED_ARTIFACT_BYTES + 1)
        with self.assertRaises(TransportBoundaryError):
            client.download_version("exact-id", object_name=oversized["fileName"],
                                    expected_size=oversized["contentLength"], sink=io.BytesIO())
        self.assertFalse(any(op == "b2_download_file_by_id" for op, _, _ in provider.calls))

    def test_enumeration_preserves_actions_and_does_not_normalize_unicode(self):
        provider = Provider(Role.RESTORE)
        names = [CONFIG.prefix + "é", CONFIG.prefix + "e\u0301", NAME, NAME]
        actions = ["hide", "start", "future-action", "upload"]
        provider.pages = [{"files": [provider.version(name=name, action=action, file_id=str(i))
                                     for i, (name, action) in enumerate(zip(names, actions))],
                           "nextFileName": None, "nextFileId": None}]
        client = self.connect(provider)
        page = client.list_version_page()
        self.assertEqual([v.object_name for v in page.versions], names)
        self.assertEqual([v.action for v in page.versions], actions)
        self.assertEqual([op for op, _, _ in provider.calls],
                         ["b2_authorize_account", "b2_list_file_versions"])

    def test_listing_name_and_cursor_byte_bounds_and_foreign_scope_fail_closed(self):
        provider = Provider(Role.RESTORE)
        client = self.connect(provider)
        bad_names = [CONFIG.prefix + "\x00", CONFIG.prefix + "\n", CONFIG.prefix + "\x7f",
                     CONFIG.prefix + "\ud800", CONFIG.prefix + "界" * 342,
                     CONFIG.prefix + "x" * 1024, "foreign/界", "", None, 123]
        for name in bad_names:
            for position in ("row", "next", "input"):
                with self.subTest(name=repr(name), position=position):
                    provider.pages = [{"files": [provider.version(name=name)] if position == "row" else [],
                                       "nextFileName": name if position == "next" else None,
                                       "nextFileId": "id" if position == "next" else None}]
                    with self.assertRaises(TransportBoundaryError):
                        client.list_version_page(VersionCursor(name, "id") if position == "input" else None)
        for field in ("accountId", "bucketId"):
            provider.pages = [{"files": [{**provider.version(), field: "foreign"}]}]
            with self.assertRaises(TransportBoundaryError):
                client.list_version_page()

    def test_utf8_name_exact_byte_limit_and_repeated_cursor(self):
        provider = Provider(Role.RESTORE)
        client = self.connect(provider)
        available = 1024 - len(CONFIG.prefix.encode("utf-8"))
        name = CONFIG.prefix + "界" * (available // 3) + "x" * (available % 3)
        self.assertEqual(len(name.encode("utf-8")), 1024)
        provider.pages = [{"files": [provider.version(name=name)],
                           "nextFileName": name, "nextFileId": "next-id"}]
        page = client.list_version_page()
        self.assertEqual(page.versions[0].object_name, name)
        provider.pages = [{"files": [], "nextFileName": name, "nextFileId": "next-id"}]
        with self.assertRaises(TransportBoundaryError):
            client.list_version_page(page.next_cursor)

    def test_malformed_listing_sizes_and_incomplete_protocol_fail_closed(self):
        provider = Provider(Role.RESTORE)
        client = self.connect(provider)
        for size in (-1, True, 1.5, "10", None, 1 << 63):
            provider.pages = [{"files": [{**provider.version(), "contentLength": size}]}]
            with self.subTest(size=size), self.assertRaises(TransportBoundaryError):
                client.list_version_page()
        for page in ({"files": None}, {"files": {}}, {"files": [{}]},
                     {"files": [], "nextFileName": NAME, "nextFileId": None},
                     {"files": [], "nextFileName": None, "nextFileId": "id"}):
            provider.pages = [page]
            with self.subTest(page=page), self.assertRaises(TransportBoundaryError):
                client.list_version_page()

    def test_oversized_exact_backup_metadata_still_cannot_download(self):
        provider = Provider(Role.RESTORE)
        oversized = {**provider.version(), "contentLength": MAX_ENCRYPTED_ARTIFACT_BYTES + 1}
        provider.pages = [{"files": [oversized]}]
        provider.response_mutation = lambda raw: oversized
        client = self.connect(provider)
        self.assertEqual(client.list_version_page().versions[0].size_bytes, oversized["contentLength"])
        with self.assertRaises(TransportBoundaryError):
            client.get_version("exact-id", object_name=NAME)
        for size in (len(provider.data), oversized["contentLength"]):
            with self.assertRaises(TransportBoundaryError):
                client.download_version("exact-id", object_name=NAME, expected_size=size, sink=io.BytesIO())
        self.assertFalse(any(op == "b2_download_file_by_id" for op, _, _ in provider.calls))

    def test_sdk_download_redirect_is_rejected_without_body_or_sink_write(self):
        provider = Provider(Role.RESTORE)
        def redirect(raw):
            raw.status_code = 307
            raw.headers["Location"] = "https://other.example.test/next"
            raw.raw = Body(b"x" * (2 * MAX_API_RESPONSE_BYTES))
            return raw
        provider.download_mutation = redirect
        client = self.connect(provider)
        sink = io.BytesIO()
        with self.assertRaises(TransportBoundaryError):
            client.download_version("exact-id", object_name=NAME, expected_size=len(provider.data), sink=sink)
        self.assertEqual(sink.getvalue(), b"")
        self.assertEqual(provider.last_response.raw.tell(), 0)
        self.assertTrue(provider.last_response.raw.was_closed)
        self.assertTrue(provider.last_response.raw.connection_released)

    def test_exact_id_metadata_retention_and_streamed_download(self):
        provider = Provider(Role.RESTORE)
        client = self.connect(provider)
        version = client.get_version("exact-id", object_name=NAME)
        self.assertEqual(version.retention.mode, "governance")
        self.assertEqual(version.upload_timestamp_ms, 1700000000000)
        sink = io.BytesIO()
        result = client.download_version("exact-id", object_name=NAME, expected_size=len(provider.data), sink=sink)
        self.assertEqual(sink.getvalue(), provider.data)
        self.assertEqual(result.actual_sha256, hashlib.sha256(provider.data).hexdigest())
        self.assertTrue(provider.last_response.raw.was_closed)
        self.assertFalse(hasattr(client, "upload_file"))
        self.assertFalse(hasattr(result, "offsite_committed_verified"))

    def test_atime_alone_is_not_frozen_file_mutation(self):
        values = dict(st_dev=1, st_ino=2, st_size=3, st_mtime_ns=4, st_ctime_ns=5)
        before = types.SimpleNamespace(**values, st_atime_ns=10)
        after = types.SimpleNamespace(**values, st_atime_ns=11)
        self.assertEqual(_file_stamp(before), _file_stamp(after))
        for field in values:
            mutated = types.SimpleNamespace(**{**values, field: 100}, st_atime_ns=11)
            self.assertNotEqual(_file_stamp(before), _file_stamp(mutated))

    def test_retention_unavailable_is_observation_not_policy_success(self):
        provider = Provider(Role.RESTORE)
        provider.response_mutation = lambda raw: {
            **raw, "fileRetention": {"isClientAuthorizedToRead": False, "value": None},
            "uploadTimestamp": None,
        }
        client = self.connect(provider)
        version = client.get_version("exact-id", object_name=NAME)
        self.assertEqual(version.retention.mode, "unknown")
        self.assertIsNone(version.retention.retain_until_timestamp)
        self.assertIsNone(version.upload_timestamp_ms)

    def test_exact_version_substitution_rejected(self):
        for field, value in (("bucketId", "foreign"), ("accountId", "foreign"), ("fileId", "other"), ("fileName", ROOT + "receipt")):
            provider = Provider(Role.RESTORE)
            provider.response_mutation = lambda raw: {**raw, field: value}
            client = self.connect(provider)
            with self.assertRaises(TransportBoundaryError):
                client.get_version("exact-id", object_name=NAME)

    def test_actual_download_overflow_lies_missing_length_and_wrong_id(self):
        for mutation in (
            lambda r: r.headers.update({"Content-Length": "1"}) or r,
            lambda r: r.headers.pop("Content-Length") and r,
            lambda r: r.headers.update({"x-bz-file-id": "other"}) or r,
            lambda r: setattr(r, "raw", Body(provider.data + b"overflow")) or r,
        ):
            provider = Provider(Role.RESTORE)
            provider.download_mutation = mutation
            client = self.connect(provider)
            sink = io.BytesIO()
            with self.assertRaises(TransportBoundaryError):
                client.download_version("exact-id", object_name=NAME, expected_size=len(provider.data), sink=sink)
            self.assertLessEqual(len(sink.getvalue()), len(provider.data))
            self.assertTrue(provider.last_response.raw.was_closed)


class HttpBoundaryTests(unittest.TestCase):
    def session(self, raw):
        session = BoundedSdkSession()
        adapter = ProviderAdapter(lambda *args, **kwargs: raw)
        # B2Http installs its own adapters during construction. Intercept only
        # adapter selection so that SDK setup cannot accidentally reach a socket.
        transport = patch.object(session, "get_adapter", return_value=adapter)
        transport.start()
        self.addCleanup(transport.stop)
        self.addCleanup(session.close)
        return session, adapter

    def test_location_redirect_rejected_before_requests_consumes_body(self):
        for status in (301, 302, 303, 307, 308):
            for declared in (None, "1", str(2 * MAX_API_RESPONSE_BYTES)):
                for stream in (False, True):
                    with self.subTest(status=status, declared=declared, stream=stream):
                        raw = response(b"x" * (2 * MAX_API_RESPONSE_BYTES), status=status,
                                       headers={"Location": "https://other.example.test/next"})
                        if declared is None:
                            raw.headers.pop("Content-Length")
                        else:
                            raw.headers["Content-Length"] = declared
                        adapter = ProviderAdapter(lambda *args, **kwargs: raw)
                        with BoundedSdkSession() as session:
                            session.mount("https://", adapter)
                            with self.assertRaises(TransportBoundaryError):
                                session.request("GET", "https://api.example.test/test", stream=stream)
                        self.assertEqual(adapter.calls, 1)
                        self.assertTrue(raw.raw.was_closed)
                        self.assertTrue(raw.raw.connection_released)
                        self.assertEqual(raw.raw.tell(), 0)
                        self.assertIs(raw._content, False)

    def test_oversized_response_rejected_before_sdk_json_parser(self):
        for declared in (None, "1", str(MAX_API_RESPONSE_BYTES + 1)):
            for status in (200, 400):
                raw = response(b"x" * (MAX_API_RESPONSE_BYTES + 1), status=status)
                if declared is None:
                    raw.headers.pop("Content-Length")
                else:
                    raw.headers["Content-Length"] = declared
                session, adapter = self.session(raw)
                http = B2Http(B2HttpApiConfig(http_session_factory=lambda: session, install_clock_skew_hook=False))
                with patch("json.loads", side_effect=AssertionError("JSON parser reached")) as loads:
                    with self.assertRaises(Exception) as error:
                        http.post_json_return_json("https://api.example.test/b2_list_file_versions", {}, {}, try_count=1)
                    self.assertNotIn("JSON parser reached", str(error.exception))
                    loads.assert_not_called()
                    self.assertEqual(adapter.calls, 1)
                self.assertTrue(raw.raw.was_closed)
                self.assertTrue(raw.raw.connection_released)
                self.assertEqual(raw.raw.tell(), 0 if declared == str(MAX_API_RESPONSE_BYTES + 1) else MAX_API_RESPONSE_BYTES + 1)
                self.assertIs(raw._content, False)

    def test_at_limit_json_buffering_and_encoded_response_rejection(self):
        body = b'"' + b'a' * (MAX_API_RESPONSE_BYTES - 2) + b'"'
        raw = response(body)
        session, _ = self.session(raw)
        http = B2Http(B2HttpApiConfig(http_session_factory=lambda: session, install_clock_skew_hook=False))
        self.assertEqual(len(http.post_json_return_json("https://api.example.test/list", {}, {}, try_count=1)), MAX_API_RESPONSE_BYTES - 2)
        raw = response(b"bad", headers={"Content-Encoding": "gzip"})
        session, _ = self.session(raw)
        with self.assertRaises(TransportBoundaryError):
            session.request("GET", "https://api.example.test/list")
        self.assertEqual(raw.raw.tell(), 0)
        self.assertTrue(raw.raw.was_closed)

    def test_download_declared_maximum_rejected_before_body_and_redirect_blocked(self):
        for raw in (response(b"", headers={"Content-Length": str(MAX_ENCRYPTED_ARTIFACT_BYTES + 1)}), response(b"", status=302)):
            session, _ = self.session(raw)
            with self.assertRaises(TransportBoundaryError):
                session.request("GET", "https://download.example.test/test", stream=True)
            self.assertTrue(raw.raw.was_closed)

    def test_streaming_success_and_error_bytes_remain_bounded(self):
        for status in (200, 206, 400, 500):
            maximum = 17 if status in (200, 206) else MAX_API_RESPONSE_BYTES
            for declared in (None, "1", str(maximum + 1)):
                with self.subTest(status=status, declared=declared):
                    raw = response(b"x" * (maximum + 1), status=status)
                    if declared is None:
                        raw.headers.pop("Content-Length")
                    else:
                        raw.headers["Content-Length"] = declared
                    session, adapter = self.session(raw)
                    session.download_limit = 17
                    with self.assertRaises(TransportBoundaryError):
                        received = session.request("GET", "https://download.example.test/test", stream=True)
                        list(received.iter_content())
                    self.assertEqual(raw.raw.tell(), 0 if declared == str(maximum + 1) else maximum + 1)
                    self.assertTrue(raw.raw.was_closed)
                    self.assertTrue(raw.raw.connection_released)
                    self.assertIs(raw._content, False)
                    self.assertEqual(adapter.calls, 1)

    def test_sdk_redirect_guard_runs_before_parser_and_optional_response_hooks(self):
        for status in (301, 302, 303, 307, 308):
            raw = response(b"x" * (2 * MAX_API_RESPONSE_BYTES), status=status,
                           headers={"Location": "https://other.example.test/next"})
            session, adapter = self.session(raw)
            session.hooks["response"].append(lambda *a, **kw: self.fail("Later hook reached"))
            http = B2Http(B2HttpApiConfig(http_session_factory=lambda: session, install_clock_skew_hook=False))
            with patch("json.loads", side_effect=AssertionError("JSON parser reached")) as loads:
                with self.assertRaises(Exception) as error:
                    http.post_json_return_json("https://api.example.test/b2_list_file_versions", {}, {}, try_count=1)
                self.assertNotIn("Later hook reached", str(error.exception))
                loads.assert_not_called()
            self.assertEqual(raw.raw.tell(), 0)
            self.assertTrue(raw.raw.was_closed)
            self.assertTrue(raw.raw.connection_released)
            self.assertEqual(adapter.calls, 1)


if __name__ == "__main__":
    unittest.main()
