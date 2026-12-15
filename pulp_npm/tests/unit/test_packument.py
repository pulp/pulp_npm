import asyncio
import json
import os
import tempfile
import unittest
from types import SimpleNamespace

from aiohttp import web
from aiohttp.client_exceptions import ClientConnectionError, ClientResponseError
from aiohttp.test_utils import TestClient, TestServer

from pulp_npm.app.packument import (
    PackumentResponse,
    UpstreamPackumentError,
    rewrite_upstream_packument,
)

PREFIX = "https://pulp.example/pulp/content/npm/"
UPSTREAM = "https://registry.example"


def _packument(base_url, *versions):
    return {
        "name": "pkg",
        "dist-tags": {"latest": versions[-1]},
        "versions": {
            version: {"version": version, "dist": {"tarball": f"{base_url}pkg/-/pkg-{version}.tgz"}}
            for version in versions
        },
    }


class _Remote:
    """Stands in for an NpmRemote whose downloads all end in ``outcome``."""

    url = f"{UPSTREAM}/"

    def __init__(self, outcome):
        self.outcome = outcome

    def get_downloader(self, url):
        async def run():
            if isinstance(self.outcome, BaseException):
                raise self.outcome
            fd, path = tempfile.mkstemp()
            with os.fdopen(fd, "wb") as f:
                f.write(self.outcome)
            return SimpleNamespace(path=path)

        return SimpleNamespace(run=run)


def _response_error(status):
    return ClientResponseError(SimpleNamespace(real_url=UPSTREAM), (), status=status, message="x")


class TestRewriteUpstreamPackument(unittest.TestCase):
    def test_tarballs_point_at_pulp(self):
        data = rewrite_upstream_packument(_packument(f"{UPSTREAM}/", "1.0.0"), "pkg", PREFIX)
        self.assertEqual(
            data["versions"]["1.0.0"]["dist"]["tarball"], f"{PREFIX}pkg/-/pkg-1.0.0.tgz"
        )

    def test_malformed_documents_are_upstream_failures(self):
        for data in (
            [],
            None,
            {"versions": []},
            {"dist-tags": None},
            {"versions": {"1.0.0": None}},
            {"versions": {"1.0.0": {"dist": None}}},
        ):
            with self.subTest(data=data), self.assertRaises(UpstreamPackumentError) as ctx:
                rewrite_upstream_packument(data, "pkg", PREFIX)
            self.assertEqual(ctx.exception.status, 502)


class TestPackumentResponse(unittest.TestCase):
    """Serve the response through a real aiohttp app, as the content app does."""

    def _request(self, outcome, local=None, method="GET"):
        async def handler(request):
            return PackumentResponse(
                remote=_Remote(outcome), name="pkg", tarball_url_prefix=PREFIX, local=local
            )

        async def run():
            app = web.Application()
            app.router.add_get("/pkg", handler)
            async with TestClient(TestServer(app)) as client:
                response = await client.request(method, "/pkg")
                return response.status, response.headers, await response.read()

        return asyncio.run(run())

    def test_pull_through_packument(self):
        upstream = json.dumps(_packument(f"{UPSTREAM}/", "1.0.0")).encode()
        status, headers, body = self._request(upstream)
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("application/json"))
        self.assertEqual(json.loads(body), _packument(PREFIX, "1.0.0"))

    def test_merges_with_local(self):
        upstream = json.dumps(_packument(f"{UPSTREAM}/", "1.0.0", "2.0.0")).encode()
        status, _, body = self._request(upstream, local=_packument(PREFIX, "2.0.0", "3.0.0"))
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(set(data["versions"]), {"1.0.0", "2.0.0", "3.0.0"})
        self.assertEqual(data["dist-tags"], {"latest": "2.0.0"})

    def test_upstream_failure_serves_local(self):
        for outcome in (ClientConnectionError("refused"), _response_error(404), b"[]"):
            with self.subTest(outcome=outcome), self.assertLogs("pulp_npm.app.packument"):
                status, _, body = self._request(outcome, local=_packument(PREFIX, "1.0.0"))
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), _packument(PREFIX, "1.0.0"))

    def test_upstream_failure_without_local(self):
        for outcome, expected in (
            (_response_error(404), 404),
            (ClientConnectionError("refused"), 502),
            (asyncio.TimeoutError(), 502),
            (_response_error(503), 502),
            (b"not json", 502),
            (b'{"versions": {"1.0.0": {"dist": null}}}', 502),
            (RuntimeError("unexpected"), 502),
        ):
            with self.subTest(outcome=outcome), self.assertLogs("pulp_npm.app.packument"):
                status, _, body = self._request(outcome)
            self.assertEqual(status, expected)
            self.assertIn("error", json.loads(body))

    def test_head_has_no_body(self):
        upstream = json.dumps(_packument(f"{UPSTREAM}/", "1.0.0")).encode()
        status, headers, body = self._request(upstream, method="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers["Content-Length"]), 0)
