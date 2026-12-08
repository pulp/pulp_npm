# coding=utf-8
"""Tests for native npm/yarn publish (PUT /<package>) against pulp_npm registry endpoints."""

import asyncio
import base64
import io
import json
import os
import tarfile
import uuid
from urllib.parse import urljoin

import aiohttp
import pytest


def _pulp_base_url():
    protocol = os.environ.get("API_PROTOCOL", "https")
    host = os.environ.get("API_HOST", "pulp")
    port = os.environ.get("API_PORT", "443")
    return f"{protocol}://{host}:{port}"


def _pulp_auth():
    return aiohttp.BasicAuth(
        os.environ.get("ADMIN_USERNAME", "admin"),
        os.environ.get("ADMIN_PASSWORD", "password"),
    )


def _build_npm_tgz(name="test-pkg", version="1.0.0", extra_manifest=None):
    """Build a minimal npm .tgz tarball in-memory and return bytes."""
    manifest = {"name": name, "version": version}
    if extra_manifest:
        manifest.update(extra_manifest)
    package_json = json.dumps(manifest).encode()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo(name="package/package.json")
        info.size = len(package_json)
        tar.addfile(info, io.BytesIO(package_json))
    buf.seek(0)
    return buf.read()


def _build_publish_body(name, version, tgz_bytes, extra_manifest=None):
    """Build the JSON body that npm/yarn sends on ``PUT /<package>``."""
    base_name = name.split("/")[-1] if "/" in name else name
    tarball_filename = f"{base_name}-{version}.tgz"
    version_manifest = {
        "name": name,
        "version": version,
        "dist": {"tarball": f"{name}/-/{tarball_filename}"},
    }
    if extra_manifest:
        version_manifest.update(extra_manifest)
    return {
        "_id": name,
        "name": name,
        "dist-tags": {"latest": version},
        "versions": {version: version_manifest},
        "_attachments": {
            tarball_filename: {
                "content_type": "application/octet-stream",
                "data": base64.b64encode(tgz_bytes).decode(),
                "length": len(tgz_bytes),
            }
        },
    }


def _npm_publish_url(base_path, package_name, domain=None):
    """Build the URL for a PUT publish request."""
    escaped = package_name.replace("/", "%2F")
    if domain:
        return f"{_pulp_base_url()}/npm/{domain}/{base_path}/{escaped}"
    return f"{_pulp_base_url()}/npm/{base_path}/{escaped}"


def _npm_meta_url(base_path, suffix, domain=None):
    """Build a URL for registry meta-endpoints (``-/ping``, ``-/whoami``, etc.)."""
    if domain:
        return f"{_pulp_base_url()}/npm/{domain}/{base_path}/{suffix}"
    return f"{_pulp_base_url()}/npm/{base_path}/{suffix}"


def _run(coro):
    return asyncio.run(coro)


async def _put_publish(url, body, auth=None):
    async with aiohttp.ClientSession(auth=auth or _pulp_auth()) as session:
        async with session.put(url, json=body, ssl=False) as resp:
            text = await resp.text()
            return resp.status, text


async def _get(url, auth=None):
    async with aiohttp.ClientSession(auth=auth or _pulp_auth()) as session:
        async with session.get(url, ssl=False) as resp:
            text = await resp.text()
            return resp.status, text


async def _get_with_headers(url, auth=None):
    """Fetch a URL and return status, body and headers; ``auth=None`` sends no credentials."""
    async with aiohttp.ClientSession(auth=auth) as session:
        async with session.get(url, ssl=False) as resp:
            text = await resp.text()
            return resp.status, text, dict(resp.headers)


# ---------------------------------------------------------------------------
# Publish tests
# ---------------------------------------------------------------------------


@pytest.mark.parallel
def test_publish_unscoped_package(
    npm_bindings,
    npm_repository_factory,
    npm_distribution_factory,
    monitor_task,
    pulp_settings,
):
    """Publish an unscoped package via PUT /<package> and verify it lands in the repo."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    repo = npm_repository_factory()
    distro = npm_distribution_factory(repository=repo.pulp_href)

    pkg_name = f"test-publish-{uuid.uuid4().hex[:8]}"
    version = "1.0.0"
    tgz = _build_npm_tgz(name=pkg_name, version=version)
    body = _build_publish_body(pkg_name, version, tgz)

    url = _npm_publish_url(distro.base_path, pkg_name, domain=domain)
    status, response_text = _run(_put_publish(url, body))
    assert status == 201, f"Expected 201, got {status}: {response_text}"

    repo = npm_bindings.RepositoriesNpmApi.read(repo.pulp_href)
    assert repo.latest_version_href is not None
    assert repo.latest_version_href.endswith("/versions/1/")

    ver = npm_bindings.RepositoriesNpmVersionsApi.read(repo.latest_version_href)
    assert ver.content_summary.present["npm.package"]["count"] == 1


@pytest.mark.parallel
def test_publish_scoped_package(
    npm_bindings,
    npm_repository_factory,
    npm_distribution_factory,
    monitor_task,
    pulp_settings,
):
    """Publish a scoped package (@scope/name) via PUT /@scope%2Fname."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    repo = npm_repository_factory()
    distro = npm_distribution_factory(repository=repo.pulp_href)

    scope = uuid.uuid4().hex[:6]
    pkg_name = f"@{scope}/my-lib"
    version = "2.0.0"
    tgz = _build_npm_tgz(name=pkg_name, version=version)
    body = _build_publish_body(pkg_name, version, tgz)

    url = _npm_publish_url(distro.base_path, pkg_name, domain=domain)
    status, response_text = _run(_put_publish(url, body))
    assert status == 201, f"Expected 201, got {status}: {response_text}"

    repo = npm_bindings.RepositoriesNpmApi.read(repo.pulp_href)
    ver = npm_bindings.RepositoriesNpmVersionsApi.read(repo.latest_version_href)
    assert ver.content_summary.present["npm.package"]["count"] == 1


@pytest.mark.parallel
def test_publish_duplicate_is_idempotent(
    npm_bindings,
    npm_repository_factory,
    npm_distribution_factory,
    monitor_task,
    pulp_settings,
):
    """Publishing the same version twice should succeed (idempotent)."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    repo = npm_repository_factory()
    distro = npm_distribution_factory(repository=repo.pulp_href)

    pkg_name = f"dup-pub-{uuid.uuid4().hex[:8]}"
    version = "1.0.0"
    tgz = _build_npm_tgz(name=pkg_name, version=version)
    body = _build_publish_body(pkg_name, version, tgz)

    url = _npm_publish_url(distro.base_path, pkg_name, domain=domain)
    s1, _ = _run(_put_publish(url, body))
    s2, _ = _run(_put_publish(url, body))
    assert s1 == 201
    assert s2 == 201


@pytest.mark.parallel
def test_publish_multiple_versions(
    npm_bindings,
    npm_repository_factory,
    npm_distribution_factory,
    monitor_task,
    pulp_settings,
):
    """Publish two different versions of the same package."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    repo = npm_repository_factory()
    distro = npm_distribution_factory(repository=repo.pulp_href)

    pkg_name = f"multi-ver-{uuid.uuid4().hex[:8]}"

    for ver in ("1.0.0", "2.0.0"):
        tgz = _build_npm_tgz(name=pkg_name, version=ver)
        body = _build_publish_body(pkg_name, ver, tgz)
        url = _npm_publish_url(distro.base_path, pkg_name, domain=domain)
        status, text = _run(_put_publish(url, body))
        assert status == 201, f"Expected 201 for {ver}, got {status}: {text}"

    repo = npm_bindings.RepositoriesNpmApi.read(repo.pulp_href)
    ver = npm_bindings.RepositoriesNpmVersionsApi.read(repo.latest_version_href)
    assert ver.content_summary.present["npm.package"]["count"] == 2


@pytest.mark.parallel
def test_publish_without_repository_fails(
    npm_bindings,
    npm_distribution_factory,
    pulp_settings,
):
    """Publishing to a distribution with no repository should return 400."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    distro = npm_distribution_factory()

    pkg_name = f"no-repo-{uuid.uuid4().hex[:8]}"
    tgz = _build_npm_tgz(name=pkg_name, version="1.0.0")
    body = _build_publish_body(pkg_name, "1.0.0", tgz)

    url = _npm_publish_url(distro.base_path, pkg_name, domain=domain)
    status, _ = _run(_put_publish(url, body))
    assert status == 400


@pytest.mark.parallel
def test_publish_missing_attachments_fails(
    npm_bindings,
    npm_repository_factory,
    npm_distribution_factory,
    pulp_settings,
):
    """A publish body with no _attachments should return 400."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    repo = npm_repository_factory()
    distro = npm_distribution_factory(repository=repo.pulp_href)

    pkg_name = f"no-attach-{uuid.uuid4().hex[:8]}"
    body = {
        "name": pkg_name,
        "versions": {"1.0.0": {"name": pkg_name, "version": "1.0.0"}},
    }

    url = _npm_publish_url(distro.base_path, pkg_name, domain=domain)
    status, _ = _run(_put_publish(url, body))
    assert status == 400


@pytest.mark.parallel
def test_publish_name_mismatch_fails(
    npm_bindings,
    npm_repository_factory,
    npm_distribution_factory,
    pulp_settings,
):
    """Body name != URL package name should return 400."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    repo = npm_repository_factory()
    distro = npm_distribution_factory(repository=repo.pulp_href)

    pkg_name = f"url-name-{uuid.uuid4().hex[:8]}"
    tgz = _build_npm_tgz(name="wrong-body-name", version="1.0.0")
    body = _build_publish_body("wrong-body-name", "1.0.0", tgz)

    url = _npm_publish_url(distro.base_path, pkg_name, domain=domain)
    status, _ = _run(_put_publish(url, body))
    assert status == 400


# ---------------------------------------------------------------------------
# Ping / Whoami
# ---------------------------------------------------------------------------


@pytest.mark.parallel
def test_ping(npm_distribution_factory, pulp_settings):
    """GET /-/ping should return 200 with empty JSON object."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    distro = npm_distribution_factory()
    url = _npm_meta_url(distro.base_path, "-/ping", domain=domain)
    status, text = _run(_get(url))
    assert status == 200
    assert json.loads(text) == {}


@pytest.mark.parallel
def test_whoami_authenticated(npm_distribution_factory, pulp_settings):
    """GET /-/whoami with valid credentials should return the username."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    distro = npm_distribution_factory()
    url = _npm_meta_url(distro.base_path, "-/whoami", domain=domain)
    status, text = _run(_get(url))
    assert status == 200
    data = json.loads(text)
    assert "username" in data
    assert data["username"] == os.environ.get("ADMIN_USERNAME", "admin")


# ---------------------------------------------------------------------------
# Content app whoami (the URL clients configure as their npm registry)
# ---------------------------------------------------------------------------


def _content_whoami_url(distribution, suffix="-/whoami"):
    """Build a registry meta-endpoint URL on the distribution's content path."""
    return urljoin(distribution.base_url, suffix)


def _basic_auth(username, password):
    return aiohttp.BasicAuth(username, password)


@pytest.mark.parallel
def test_whoami_content_authenticated(npm_distribution_factory):
    """GET /-/whoami on the content path returns the username and is never cached."""
    distro = npm_distribution_factory()
    status, text, headers = _run(_get_with_headers(_content_whoami_url(distro), auth=_pulp_auth()))

    assert status == 200, text
    assert json.loads(text) == {"username": os.environ.get("ADMIN_USERNAME", "admin")}
    assert "no-store" in headers.get("Cache-Control", "")
    assert "Authorization" in headers.get("Vary", "")


@pytest.mark.parallel
def test_whoami_content_trailing_slash(npm_distribution_factory):
    """GET /-/whoami/ (trailing slash) is answered too, not treated as a package path."""
    distro = npm_distribution_factory()
    status, text, _headers = _run(
        _get_with_headers(_content_whoami_url(distro, "-/whoami/"), auth=_pulp_auth())
    )

    assert status == 200, text
    assert "username" in json.loads(text)


@pytest.mark.parallel
def test_whoami_content_anonymous(npm_distribution_factory):
    """An anonymous request is challenged with 401 and a WWW-Authenticate header."""
    distro = npm_distribution_factory()
    status, text, headers = _run(_get_with_headers(_content_whoami_url(distro)))

    assert status == 401, text
    assert headers.get("WWW-Authenticate", "").lower().startswith("basic ")
    assert "no-store" in headers.get("Cache-Control", "")


@pytest.mark.parallel
def test_whoami_content_not_shared_between_users(npm_distribution_factory, gen_user):
    """Consecutive whoami requests return each caller's own identity, never a cached one."""
    distro = npm_distribution_factory()
    alice = gen_user()
    url = _content_whoami_url(distro)

    admin_status, admin_text, _admin_headers = _run(_get_with_headers(url, auth=_pulp_auth()))
    alice_status, alice_text, alice_headers = _run(
        _get_with_headers(url, auth=_basic_auth(alice.username, alice.password))
    )

    assert admin_status == 200, admin_text
    assert alice_status == 200, alice_text
    assert json.loads(admin_text)["username"] == os.environ.get("ADMIN_USERNAME", "admin")
    assert json.loads(alice_text)["username"] == alice.username
    assert "no-store" in alice_headers.get("Cache-Control", "")


@pytest.mark.parallel
def test_whoami_content_unknown_distribution(npm_distribution_factory):
    """A base path without an npm distribution is a 404 and is not cached."""
    distro = npm_distribution_factory()
    url = urljoin(distro.base_url, f"missing-{uuid.uuid4().hex}/-/whoami")
    status, text, headers = _run(_get_with_headers(url, auth=_pulp_auth()))

    assert status == 404, text
    assert "no-store" in headers.get("Cache-Control", "")


@pytest.mark.parallel
def test_whoami_content_bad_credentials(npm_distribution_factory):
    """Wrong credentials are challenged like anonymous access, not accepted."""
    distro = npm_distribution_factory()
    status, text, headers = _run(
        _get_with_headers(_content_whoami_url(distro), auth=_basic_auth("nobody", "wrong"))
    )

    assert status == 401, text
    assert headers.get("WWW-Authenticate", "").lower().startswith("basic ")


@pytest.mark.parallel
def test_whoami_content_nested_base_path(npm_distribution_factory):
    """A multi-segment base path (e.g. "team/repo") is matched across slashes."""
    distro = npm_distribution_factory(base_path=f"team/{uuid.uuid4().hex}")
    status, text, _headers = _run(_get_with_headers(_content_whoami_url(distro), auth=_pulp_auth()))

    assert status == 200, text
    assert "username" in json.loads(text)


@pytest.mark.parallel
def test_whoami_content_guarded_distribution(
    npm_bindings,
    npm_distribution_factory,
    gen_user,
    gen_object_with_cleanup,
    pulpcore_bindings,
    monitor_task,
):
    """A content guard decides before an answer is produced: 403 unless permitted."""
    distro = npm_distribution_factory()
    guard = gen_object_with_cleanup(
        pulpcore_bindings.ContentguardsRbacApi, {"name": str(uuid.uuid4())}
    )
    monitor_task(
        npm_bindings.DistributionsNpmApi.partial_update(
            distro.pulp_href, {"content_guard": guard.pulp_href}
        ).task
    )
    url = _content_whoami_url(distro)

    status, text, _headers = _run(_get_with_headers(url))
    assert status == 403, text

    unauthorized = gen_user()
    status, text, _headers = _run(
        _get_with_headers(url, auth=_basic_auth(unauthorized.username, unauthorized.password))
    )
    assert status == 403, text

    status, text, _headers = _run(_get_with_headers(url, auth=_pulp_auth()))
    assert status == 200, text


@pytest.mark.parallel
def test_whoami_content_isolated_per_domain(
    npm_distribution_factory, domain_factory, pulp_settings
):
    """A distribution is only reported in its own domain; another domain gets a 404."""
    if not pulp_settings.DOMAIN_ENABLED:
        pytest.skip("Domains are not enabled")

    domain = domain_factory()
    distro = npm_distribution_factory(pulp_domain=domain.name)

    status, text, _headers = _run(_get_with_headers(_content_whoami_url(distro), auth=_pulp_auth()))
    assert status == 200, text

    other_domain_url = _content_whoami_url(distro).replace(f"/{domain.name}/", "/default/")
    status, text, _headers = _run(_get_with_headers(other_domain_url, auth=_pulp_auth()))
    assert status == 404, text


@pytest.mark.parallel
def test_published_package_metadata_is_served_in_registry_document(
    npm_bindings,
    npm_repository_factory,
    npm_distribution_factory,
    monitor_task,
    pulp_settings,
):
    """A published package's dependencies must reach the registry document.

    A client resolves a dependency tree from the registry document alone -- it has
    not downloaded any tarball yet. If the document omits ``dependencies``, the
    install reports success and silently skips them, and the failure only shows up
    at runtime as a missing module. The same document is what carries ``integrity``,
    without which the client cannot verify the tarball it fetches.
    """
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    repo = npm_repository_factory()
    distro = npm_distribution_factory(repository=repo.pulp_href)

    pkg_name = f"meta-pub-{uuid.uuid4().hex[:8]}"
    version = "1.0.0"
    extra = {
        "dependencies": {"left-pad": "^1.3.0"},
        "peerDependencies": {"react": ">=18"},
        "engines": {"node": ">=20"},
        "license": "MIT",
    }
    tgz = _build_npm_tgz(name=pkg_name, version=version, extra_manifest=extra)
    body = _build_publish_body(pkg_name, version, tgz, extra_manifest=extra)

    url = _npm_publish_url(distro.base_path, pkg_name, domain=domain)
    status, response_text = _run(_put_publish(url, body))
    assert status == 201, f"Expected 201, got {status}: {response_text}"

    status, text = _run(_get(f"{distro.base_url}{pkg_name}"))
    assert status == 200, f"Expected 200 fetching the registry document, got {status}: {text}"
    document = json.loads(text)

    entry = document["versions"][version]
    assert entry["name"] == pkg_name
    assert entry["version"] == version
    assert entry["dependencies"] == {"left-pad": "^1.3.0"}
    assert entry["peerDependencies"] == {"react": ">=18"}
    assert entry["engines"] == {"node": ">=20"}
    assert entry["license"] == "MIT"

    # `dist` is generated by Pulp and must not be taken from the uploaded manifest,
    # or a publisher could point other clients at a tarball of their choosing.
    assert entry["dist"]["tarball"].startswith(distro.base_url)
    assert entry["dist"]["integrity"].startswith("sha512-")
    # shasum is optional; it is only present when sha1 is an allowed checksum.
    if "shasum" in entry["dist"]:
        assert len(entry["dist"]["shasum"]) == 40


@pytest.mark.parallel
def test_publish_metadata_is_read_from_tarball(
    npm_repository_factory,
    npm_distribution_factory,
    pulp_settings,
):
    """The publish request cannot override the tarball's own metadata."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    repo = npm_repository_factory()
    distro = npm_distribution_factory(repository=repo.pulp_href)

    pkg_name = f"meta-src-{uuid.uuid4().hex[:8]}"
    version = "1.0.0"
    tarball_manifest = {"dependencies": {"from-tarball": "^1.0.0"}}
    request_manifest = {"dependencies": {"from-request": "^6.6.6"}}
    tgz = _build_npm_tgz(name=pkg_name, version=version, extra_manifest=tarball_manifest)
    body = _build_publish_body(pkg_name, version, tgz, extra_manifest=request_manifest)

    url = _npm_publish_url(distro.base_path, pkg_name, domain=domain)
    status, response_text = _run(_put_publish(url, body))
    assert status == 201, f"Expected 201, got {status}: {response_text}"

    status, text = _run(_get(f"{distro.base_url}{pkg_name}"))
    assert status == 200, text
    entry = json.loads(text)["versions"][version]
    assert entry["dependencies"] == {"from-tarball": "^1.0.0"}
    assert "from-request" not in entry["dependencies"]


@pytest.mark.parallel
def test_republish_with_different_content_is_rejected(
    npm_repository_factory,
    npm_distribution_factory,
    pulp_settings,
):
    """A published name@version is immutable; conflicting bytes are rejected."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None
    repo = npm_repository_factory()
    distro = npm_distribution_factory(repository=repo.pulp_href)

    pkg_name = f"meta-immutable-{uuid.uuid4().hex[:8]}"
    version = "1.0.0"
    original_manifest = {"dependencies": {"left-pad": "^1.3.0"}}
    original_tgz = _build_npm_tgz(name=pkg_name, version=version, extra_manifest=original_manifest)
    original_body = _build_publish_body(
        pkg_name, version, original_tgz, extra_manifest=original_manifest
    )
    url = _npm_publish_url(distro.base_path, pkg_name, domain=domain)

    status, response_text = _run(_put_publish(url, original_body))
    assert status == 201, f"Expected 201, got {status}: {response_text}"

    # Same name@version, different bytes: must be rejected, not overwritten.
    poisoned_manifest = {"dependencies": {"evil-pkg": "^6.6.6"}}
    poisoned_tgz = _build_npm_tgz(name=pkg_name, version=version, extra_manifest=poisoned_manifest)
    poisoned_body = _build_publish_body(
        pkg_name, version, poisoned_tgz, extra_manifest=poisoned_manifest
    )

    status, response_text = _run(_put_publish(url, poisoned_body))
    assert status == 400, f"Expected 400, got {status}: {response_text}"

    status, text = _run(_get(f"{distro.base_url}{pkg_name}"))
    assert status == 200, text
    entry = json.loads(text)["versions"][version]
    assert entry["dependencies"] == original_manifest["dependencies"]

    # Re-publishing the exact same bytes stays idempotent.
    status, response_text = _run(_put_publish(url, original_body))
    assert status == 201, f"Expected 201, got {status}: {response_text}"


@pytest.mark.parallel
def test_republish_to_deferred_content_is_rejected(
    npm_bindings,
    npm_remote_factory,
    npm_repository_factory,
    npm_distribution_factory,
    monitor_task,
    pulp_settings,
):
    """A publish must not replace the expected bytes of deferred synced content."""
    domain = "default" if pulp_settings.DOMAIN_ENABLED else None

    remote = npm_remote_factory(url="https://registry.npmjs.org/is-even/1.0.0", policy="on_demand")
    synced_repo = npm_repository_factory(remote=remote.pulp_href)
    monitor_task(npm_bindings.RepositoriesNpmApi.sync(synced_repo.pulp_href, {}).task)
    synced_distro = npm_distribution_factory(repository=synced_repo.pulp_href)

    status, text = _run(_get(f"{synced_distro.base_url}is-even"))
    assert status == 200, text
    original_integrity = json.loads(text)["versions"]["1.0.0"]["dist"]["integrity"]

    publish_repo = npm_repository_factory()
    publish_distro = npm_distribution_factory(repository=publish_repo.pulp_href)
    conflicting_manifest = {"description": "conflicting publish"}
    tgz = _build_npm_tgz(name="is-even", version="1.0.0", extra_manifest=conflicting_manifest)
    body = _build_publish_body("is-even", "1.0.0", tgz, extra_manifest=conflicting_manifest)

    url = _npm_publish_url(publish_distro.base_path, "is-even", domain=domain)
    status, response_text = _run(_put_publish(url, body))
    assert status == 400, f"Expected 400, got {status}: {response_text}"

    status, text = _run(_get(f"{synced_distro.base_url}is-even"))
    assert status == 200, text
    assert json.loads(text)["versions"]["1.0.0"]["dist"]["integrity"] == original_integrity
