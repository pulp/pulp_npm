import asyncio
import os
import unittest
from types import SimpleNamespace

import django
from django.test import override_settings

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pulpcore.app.settings")
django.setup()

from pulp_npm.app.content import (  # noqa: E402
    _authentication_challenge_headers,
    _resolve_username,
)


class _FakeRequest(dict):
    """Minimal stand-in for an aiohttp request."""

    def __init__(self, username=None, headers=None):
        super().__init__(
            user=SimpleNamespace(is_authenticated=username is not None, username=username)
        )
        self.headers = headers or {}


def header_resolver(request):
    """Example username resolver, as a deployment would supply through settings."""
    return f"org|{request.headers['x-test-user']}"


class TestResolveUsername(unittest.TestCase):
    def _resolve(self, request):
        return asyncio.run(_resolve_username(request))

    def test_reports_the_authenticated_user(self):
        self.assertEqual(self._resolve(_FakeRequest(username="alice")), "alice")

    def test_reports_nothing_for_an_anonymous_request(self):
        self.assertIsNone(self._resolve(_FakeRequest()))

    @override_settings(NPM_WHOAMI_USERNAME_RESOLVER=header_resolver)
    def test_uses_a_configured_callable(self):
        request = _FakeRequest(headers={"x-test-user": "bob"})
        self.assertEqual(self._resolve(request), "org|bob")

    @override_settings(NPM_WHOAMI_USERNAME_RESOLVER=f"{__name__}.header_resolver")
    def test_uses_a_configured_import_path(self):
        request = _FakeRequest(headers={"x-test-user": "bob"})
        self.assertEqual(self._resolve(request), "org|bob")

    @override_settings(NPM_WHOAMI_USERNAME_RESOLVER=lambda request: None)
    def test_fails_closed_when_the_resolver_reports_nothing(self):
        self.assertIsNone(self._resolve(_FakeRequest(username="alice")))


class TestAuthenticationChallenge(unittest.TestCase):
    @override_settings(CONTENT_ORIGIN="https://packages.redhat.com")
    def test_realm_is_the_content_origin_host(self):
        self.assertEqual(
            _authentication_challenge_headers(),
            {"WWW-Authenticate": 'Basic realm="packages.redhat.com"'},
        )

    @override_settings(CONTENT_ORIGIN=None)
    def test_realm_falls_back_when_the_origin_is_unset(self):
        self.assertEqual(
            _authentication_challenge_headers(),
            {"WWW-Authenticate": 'Basic realm="pulp-content"'},
        )
