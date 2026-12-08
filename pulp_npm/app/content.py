from urllib.parse import urlparse

from aiohttp import web
from aiohttp.web_exceptions import HTTPNotFound, HTTPUnauthorized
from asgiref.sync import sync_to_async
from django.conf import settings

from pulpcore.plugin.content import Handler, app
from pulpcore.plugin.util import get_domain

from .models import NpmDistribution

_path_prefix = settings.CONTENT_PATH_PREFIX
if settings.DOMAIN_ENABLED:
    _path_prefix = f"{_path_prefix}{{pulp_domain}}/"

# A whoami answer is specific to the caller's identity, so it must never be stored by a proxy,
# a CDN or Pulp's own content cache.
_NO_STORE_HEADERS = {
    "Cache-Control": "no-store, private",
    "Vary": "Authorization, X-RH-IDENTITY",
}


def _authentication_challenge_headers():
    """Build the challenge a 401 response is required to carry (RFC 9110 section 15.5.2)."""
    realm = urlparse(settings.CONTENT_ORIGIN).hostname or "pulp-content"
    return {"WWW-Authenticate": f'Basic realm="{realm}"'}


def _match_distribution(base_path):
    """Return the npm distribution serving ``base_path`` in the request's domain, if any."""
    return (
        NpmDistribution.objects.filter(pulp_domain=get_domain(), base_path=base_path)
        .select_related("content_guard")
        .first()
    )


async def whoami(request):
    """
    Answer ``GET <registry>/-/whoami`` for an npm distribution.

    ``npm whoami`` and the commands that resolve a token identity through it (``npm access``,
    ``npm deprecate``, ``npm star``, ``npm unpublish``) request this endpoint from the registry
    URL the distribution publishes, and clients treat a 404 as "not a registry" and abort, so it
    has to be served by the content app and not only by the REST API.

    Args:
        request (aiohttp.web.Request): The request for the registry meta endpoint.

    Returns:
        aiohttp.web.Response: ``{"username": <name>}`` for an authenticated request.

    Raises:
        HTTPNotFound: When no npm distribution serves the requested base path.
        HTTPUnauthorized: When the request carries no valid credentials.
        HTTPForbidden: When the distribution's content guard denies the request.
    """
    base_path = request.match_info["path"].rstrip("/")
    distribution = await sync_to_async(_match_distribution, thread_sensitive=True)(base_path)
    if distribution is None:
        raise HTTPNotFound(reason=f"No npm distribution with base path '{base_path}'.")

    if distribution.content_guard_id:
        # Delegate to pulpcore so guard semantics and any deployment specific authentication
        # challenge stay identical to content serving. Raises for a denied request.
        await sync_to_async(Handler._permit, thread_sensitive=True)(request, distribution)

    user = request.get("user")
    if not user or not user.is_authenticated:
        raise HTTPUnauthorized(
            reason="Authentication required.",
            headers={**_NO_STORE_HEADERS, **_authentication_challenge_headers()},
        )

    return web.json_response({"username": user.username}, headers=_NO_STORE_HEADERS)


# Registered at import time, i.e. before pulpcore adds its ``{path:.+}`` content route, so this
# endpoint is answered here instead of being resolved as a repository path. The trailing slash is
# registered separately: aiohttp escapes everything outside a placeholder in a route path.
app.add_routes(
    [
        web.get(_path_prefix + r"{path:.+}/-/whoami", whoami),
        web.get(_path_prefix + r"{path:.+}/-/whoami/", whoami),
    ]
)
