import secrets
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ..store import HistoryError, Store
from .jobs import Jobs
from .routes import register

ROOT = Path(__file__).parent


def create_app(store: Store, port: int, token: str) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    host = f"127.0.0.1:{port}"
    origin = "http://" + host
    session = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    cookie = f"doctor_{port}"
    templates = Jinja2Templates(directory=ROOT / "templates")
    templates.env.globals["csrf"] = csrf
    app.mount("/static", StaticFiles(directory=ROOT / "static"))

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        path = request.url.path
        if request.headers.getlist("host") != [host]:
            return Response(status_code=403)
        if request.method != "GET" and request.headers.getlist("origin") != [origin]:
            return Response(status_code=403)
        if (
            path not in ("/start", "/session")
            and not path.startswith("/static/")
            and request.cookies.get(cookie) != session
        ):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "same-origin",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'",
            }
        )
        return response

    @app.exception_handler(HistoryError)
    async def history_error(request: Request, error: Exception) -> Response:
        return PlainTextResponse(str(error), 503)

    @app.get("/start")
    async def start(request: Request) -> Response:
        return templates.TemplateResponse(request, "start.html")

    @app.post("/session")
    async def redeem(request: Request) -> Response:
        nonlocal token
        form = await request.form()
        if not token or not secrets.compare_digest(
            str(form.get("token", "")).encode(), token.encode()
        ):
            return PlainTextResponse(
                "Link expired. Restart deploy-doctor serve for a fresh link.", 403
            )
        token = ""
        response = RedirectResponse("/", 303)
        response.set_cookie(cookie, session, httponly=True, samesite="strict")
        return response

    register(app, store, Jobs(store), templates, csrf)
    return app
