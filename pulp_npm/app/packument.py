"""Packuments that include the upstream registry's document.

``NpmDistribution.content_handler`` runs in pulpcore's thread-sensitive ``sync_to_async``
executor, a single thread that every content request shares. Fetching from the remote
there would stall all of them for as long as the remote takes to answer. The handler
therefore only does the database work and returns a ``PackumentResponse``; aiohttp
prepares that response on the event loop, which is where the upstream fetch runs.
"""

import asyncio
import json
import os
from contextlib import suppress
from logging import getLogger

from aiohttp import ClientError
from aiohttp.client_exceptions import ClientResponseError
from aiohttp.web import StreamResponse

logger = getLogger(__name__)


class UpstreamPackumentError(Exception):
    """The remote did not provide a usable packument.

    ``status`` is the status to answer with when there is no local content to fall back
    on: 404 when the remote does not know the package, 502 for any other failure.
    """

    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def rewrite_upstream_packument(data, name, tarball_url_prefix):
    """Validate an upstream packument and point its tarball URLs at Pulp, in place.

    Raises ``UpstreamPackumentError`` if a part the response depends on is not a JSON
    object, so that a malformed document fails cleanly instead of with a server error.
    """
    if not isinstance(data, dict):
        raise UpstreamPackumentError("the packument is not a JSON object")
    if not isinstance(data.get("dist-tags", {}), dict):
        raise UpstreamPackumentError("'dist-tags' is not a JSON object")
    versions = data.get("versions", {})
    if not isinstance(versions, dict):
        raise UpstreamPackumentError("'versions' is not a JSON object")

    for version, version_data in versions.items():
        if not isinstance(version_data, dict) or not isinstance(version_data.get("dist"), dict):
            raise UpstreamPackumentError(f"version '{version}' has no 'dist' object")
        dist = version_data["dist"]
        tarball = dist.get("tarball")
        if isinstance(tarball, str) and tarball:
            filename = tarball.rsplit("/", 1)[-1]
            dist["tarball"] = f"{tarball_url_prefix}{name}/-/{filename}"
    return data


def merge_packuments(local, upstream):
    """Upstream's packument plus local-only versions; upstream entries and tags win.

    Both arguments must already be valid: ``local`` as built from repository content,
    ``upstream`` as returned by ``rewrite_upstream_packument``.
    """
    merged = dict(upstream)
    versions = dict(upstream.get("versions", {}))
    for version, entry in local["versions"].items():
        versions.setdefault(version, entry)
    merged["versions"] = versions
    if not merged.get("dist-tags"):
        merged["dist-tags"] = local["dist-tags"]
    return merged


def _load_packument(path, name, tarball_url_prefix):
    try:
        with open(path, encoding="utf-8") as fd:
            data = json.load(fd)
    except (OSError, ValueError) as exc:
        raise UpstreamPackumentError(f"the response is not valid JSON: {exc}") from exc
    return rewrite_upstream_packument(data, name, tarball_url_prefix)


async def fetch_upstream_packument(remote, name, tarball_url_prefix):
    """Download ``name``'s packument from ``remote``, with tarball URLs pointing at Pulp."""
    url = f"{remote.url.rstrip('/')}/{name}"
    downloader = None
    result = None
    try:
        # The downloader's aiohttp session belongs to the remote's download factory and
        # must be created inside the running loop, so it is built here.
        downloader = remote.get_downloader(url=url)
        result = await downloader.run()
        # Parsing a large packument takes long enough to hold up the event loop.
        return await asyncio.to_thread(_load_packument, result.path, name, tarball_url_prefix)
    except ClientResponseError as exc:
        status = 404 if exc.status == 404 else 502
        raise UpstreamPackumentError(
            f"'{url}' answered {exc.status} {exc.message}", status=status
        ) from exc
    except (ClientError, asyncio.TimeoutError) as exc:
        raise UpstreamPackumentError(f"'{url}' could not be reached: {exc!r}") from exc
    finally:
        if downloader is not None and (session := getattr(downloader, "session", None)):
            await session.close()
        # Packuments are mutable, so the temporary download is not kept.
        if result is not None and result.path:
            with suppress(OSError):
                os.unlink(result.path)


class PackumentResponse(StreamResponse):
    """A packument that is completed from the remote when aiohttp prepares it.

    ``local`` is the packument built from repository content, or None. If the remote
    fails, ``local`` is served on its own; without it the response is 404 or 502.

    This is a ``StreamResponse`` rather than a ``Response`` so that pulpcore's content
    cache does not store it: the upstream part changes without a new repository version.
    """

    def __init__(self, *, remote, name, tarball_url_prefix, local=None):
        super().__init__()
        self.content_type = "application/json"
        self._remote = remote
        self._name = name
        self._tarball_url_prefix = tarball_url_prefix
        self._local = local

    async def prepare(self, request):
        if self.prepared:
            return await super().prepare(request)

        body = (await self._render()).encode("utf-8")
        self.content_length = len(body)
        writer = await super().prepare(request)
        if request.method != "HEAD":
            await self.write(body)
        return writer

    async def _render(self):
        try:
            upstream = await fetch_upstream_packument(
                self._remote, self._name, self._tarball_url_prefix
            )
        except Exception as exc:
            # aiohttp does not turn an exception raised while preparing into an error
            # response, so every failure is answered here.
            if not isinstance(exc, UpstreamPackumentError):
                logger.exception("Failed to fetch npm metadata for '%s'", self._name)
                exc = UpstreamPackumentError("failed to fetch the packument from the remote")
            elif exc.status == 404 and self._local is None:
                logger.info("No npm metadata for '%s': %s", self._name, exc)
            else:
                logger.warning("Failed to fetch npm metadata for '%s': %s", self._name, exc)
            if self._local is None:
                self.set_status(exc.status)
                return json.dumps({"error": str(exc)})
            data = self._local
        else:
            data = merge_packuments(self._local, upstream) if self._local else upstream
        return await asyncio.to_thread(json.dumps, data)
