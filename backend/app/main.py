from contextlib import asynccontextmanager
from mimetypes import add_type
from pathlib import Path
from secrets import token_urlsafe

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import async_sessionmaker

from . import auth, store
from .config import Settings
from .database import build_engine
from .errors import ApiError, handle_api_error, handle_validation_error


def create_app(settings: Settings | None = None):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = build_engine(settings.database_url)
        app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
        app.state.dummy_password_hash = await auth.hash_password(token_urlsafe(32))
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(title="vCraft API", version="0.2.0", lifespan=lifespan)
    app.state.settings = settings
    app.add_exception_handler(ApiError, handle_api_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def protect_requests(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            same_origin = f"{request.url.scheme}://{request.url.netloc}"
            if (
                request.method == "POST"
                and origin
                and origin not in [same_origin, *settings.allowed_origins]
            ):
                response = ApiError(
                    403, "FORBIDDEN_ORIGIN", "Nguồn yêu cầu không hợp lệ."
                ).response()
            else:
                response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
        else:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "vcraft-api"}

    app.include_router(auth.router)
    app.include_router(store.router)
    generate_openapi = app.openapi

    def openapi():
        schema = generate_openapi()
        for path in schema["paths"].values():
            for operation in path.values():
                responses = operation.get("responses", {})
                if responses.get("422", {}).get("description") == "Validation Error":
                    del responses["422"]
        return schema

    app.openapi = openapi

    frontend = Path(__file__).resolve().parents[2] / "frontend"
    if frontend.is_dir():
        add_type("image/webp", ".webp")
        add_type("font/woff2", ".woff2")
        app.mount("/", StaticFiles(directory=frontend, html=True), name="web")
    return app


app = create_app()
