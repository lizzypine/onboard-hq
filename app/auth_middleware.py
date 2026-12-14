"""Streaming-preserving cookie, origin and captured-session HTTP gate."""

from starlette.requests import ClientDisconnect, HTTPConnection
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth_config import AuthSettings, load_auth_settings
from app.auth_errors import AUTH_ERRORS, auth_error
from app.auth_models import SessionAccess
from app.database import DatabaseUnavailable
from app.demo_http import DemoBodyTooLarge, demo_http_error, prepare_demo_receive
from app.repository.auth_sessions import SessionRepository
from app.rules.auth import AuthenticationRequired, AuthForbidden, SessionChanged

LOGIN_ASSETS = {
    "/static/login.js", "/static/auth.css", "/static/brand.css",
    "/static/onboarding-landscape.png", "/static/favicon.svg",
}
DATA_PREFIXES = {"providers", "provider-types", "updates", "suggestions", "status-choices", "knowledge", "qa"}


def require_same_origin(connection: HTTPConnection, settings: AuthSettings) -> None:
    if (connection.headers.get("origin") != settings.origin
            or connection.headers.get("x-onboard-request") != "1"
            or connection.headers.get("content-type", "").split(";", 1)[0].strip() != "application/json"):
        raise AuthForbidden("Same-origin requests are required.")


class SessionAuthMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def _resolve(self, connection: HTTPConnection, settings: AuthSettings) -> SessionAccess:
        token = connection.cookies.get(settings.cookie_name)
        pool = getattr(connection.app.state, "pool", None)
        if not token or pool is None:
            raise AuthenticationRequired("Authentication required.")
        return await SessionRepository(pool).resolve(token, allow_expired=connection.url.path == "/auth/logout")

    async def _gate(self, scope: Scope) -> Response | None:
        path, method = scope["path"], scope["method"]
        if path == "/healthz" and method in {"GET", "HEAD"}:
            return None
        settings = load_auth_settings()
        if settings.disabled:
            return None
        connection = HTTPConnection(scope)
        if method in {"GET", "HEAD"} and (path == "/login" or path in LOGIN_ASSETS):
            return None
        if path == "/auth/login" and method == "POST":
            require_same_origin(connection, settings)
            return None
        try:
            access = await self._resolve(connection, settings)
        except AuthenticationRequired:
            if path == "/" and method in {"GET", "HEAD"}:
                return RedirectResponse("/login", status_code=303)
            raise
        data_path = path.strip("/").split("/", 1)[0] in DATA_PREFIXES
        if (data_path or path == "/auth/logout") and connection.headers.get("x-session-context") != str(access.context_id):
            raise SessionChanged("The session changed.")
        if method not in {"GET", "HEAD", "OPTIONS"}:
            require_same_origin(connection, settings)
        scope.setdefault("state", {})["access"] = access
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        try:
            response = await self._gate(scope)
            if response is None:
                receive = await prepare_demo_receive(scope, receive)
        except AUTH_ERRORS as error:
            response = auth_error(error)
        except DatabaseUnavailable:
            response = JSONResponse({"detail": "Authentication is unavailable."}, status_code=503)
        except DemoBodyTooLarge as error:
            response = demo_http_error(error)
        except ClientDisconnect:
            return

        async def private_send(message: Message) -> None:
            if message["type"] == "http.response.start" and scope["path"] not in LOGIN_ASSETS:
                headers = [(key, value) for key, value in message.get("headers", []) if key.lower() != b"cache-control"]
                message["headers"] = [*headers, (b"cache-control", b"no-store")]
            await send(message)

        if response is not None:
            await response(scope, receive, private_send)
        else:
            await self.app(scope, receive, private_send)
