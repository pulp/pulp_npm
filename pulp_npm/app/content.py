from urllib.parse import urlparse

from aiohttp import web
from aiohttp.web_exceptions import HTTPForbidden, HTTPNotFound, HTTPUnauthorized
from asgiref.sync import sync_to_async
from django.conf import settings
from django.utils.module_loading import import_string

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
    "Vary": "Authorization",
}


def _authentication_challenge_headers():
    """Build the challenge a 401 response is required to carry (RFC 9110 section 15.5.2)."""
    realm = urlparse(settings.CONTENT_ORIGIN or "").hostname or "pulp-content"
    return {"WWW-Authenticate": f'Basic realm="{realm}"'}


def _default_username(request):
    """Report the identity DRF authentication resolved for the content app."""
    user = request.get("user")
    if user and user.is_authenticated:
        return user.username
    return None


async def _resolve_username(request):
    """
    Resolve the username to report for the request.

    Deployments that authenticate the content app from a header, a client certificate or another
    gateway assertion can name a callable in the ``NPM_WHOAMI_USERNAME_RESOLVER`` setting. It
    receives the request and returns the username to report, or ``None`` to answer 401. Without
    that setting the identity DRF authentication resolved is reported.

    The callable runs in a worker thread, so it may query the database.
    """
    resolver = getattr(settings, "NPM_WHOAMI_USERNAME_RESOLVER", None)
    if not resolver:
        return _default_username(request)
    if isinstance(resolver, str):
        resolver = import_string(resolver)
    return await sync_to_async(resolver, thread_sensitive=True)(request)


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
        aiohttp.web.Response: ``{"username": <name>}`` for an identified request.

    Raises:
        HTTPNotFound: When no npm distribution serves the requested base path.
        HTTPUnauthorized: When the request carries no identity.
        HTTPForbidden: When the distribution's content guard denies the request.
    """
    base_path = request.match_info["path"].strip("/")
    distribution = await sync_to_async(_match_distribution, thread_sensitive=True)(base_path)
    if distribution is None:
        # Not an npm distribution: leave the request to the content handler, which may serve a
        # published file whose path ends in "-/whoami".
        suffix = "-/whoami/" if request.path.endswith("/-/whoami/") else "-/whoami"
        try:
            return await Handler()._match_and_stream(f"{base_path}/{suffix}", request)
        except HTTPNotFound as exc:
            exc.headers.update(_NO_STORE_HEADERS)
            raise

    if distribution.content_guard_id:
        # Delegate to pulpcore so guard semantics and any deployment specific authentication
        # challenge stay identical to content serving. Raises uncacheable errors for a denied
        # request, so annotate them before they leave the app.
        try:
            await sync_to_async(Handler._permit, thread_sensitive=True)(request, distribution)
        except (HTTPUnauthorized, HTTPForbidden) as exc:
            exc.headers.update(_NO_STORE_HEADERS)
            raise

    username = await _resolve_username(request)
    if not username:
        raise HTTPUnauthorized(
            reason="Authentication required.",
            headers={**_NO_STORE_HEADERS, **_authentication_challenge_headers()},
        )

    return web.json_response({"username": username}, headers=_NO_STORE_HEADERS)


# Registered at import time, i.e. before pulpcore adds its ``{path:.+}`` content route, so this
# endpoint is answered here instead of being resolved as a repository path. The trailing slash is
# registered separately: aiohttp escapes everything outside a placeholder in a route path.
app.add_routes(
    [
        web.get(_path_prefix + r"{path:.+}/-/whoami", whoami),
        web.get(_path_prefix + r"{path:.+}/-/whoami/", whoami),
    ]
)
