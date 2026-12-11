from contextlib import asynccontextmanager
from os import environ

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import academic, academic_access, academic_email, admissions, auth, programs, whatsapp_pilot, whatsapp_cloud
from .admissions_core import AdmissionsStore
from .db import database_engine
from .security import LoginLimiter


def create_app():
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = database_engine()
        app.state.admissions = None
        try:
            app.state.admissions = AdmissionsStore.from_environment()
            yield
        finally:
            if app.state.admissions is not None:
                app.state.admissions.close()
            app.state.engine.dispose()

    docs_enabled = environ.get("API_DOCS_ENABLED", "false").lower() == "true"
    app = FastAPI(
        title="Portal académico", version="1.0.0", lifespan=lifespan,
        docs_url="/api/v1/docs" if docs_enabled else None,
        openapi_url="/api/v1/openapi.json" if docs_enabled else None,
        swagger_ui_oauth2_redirect_url=None, redoc_url=None,
    )
    app.state.origin = environ.get("APP_ORIGIN", "http://localhost:5173").rstrip("/")
    app.state.cookie_secure = environ.get("COOKIE_SECURE", "true").lower() != "false"
    app.state.login_limiter = LoginLimiter()
    app.state.signup_limiter = LoginLimiter()

    @app.middleware("http")
    async def protect_api_responses(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/v1/"):
            response.headers.setdefault("Cache-Control", "private, no-store")
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return JSONResponse(
            status_code=422,
            content={"detail": "Revisa los datos ingresados.", "fields": [
                {"field": ".".join(map(str, error["loc"])), "message": error["msg"]}
                for error in exc.errors()
            ]},
        )

    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(programs.router, prefix="/api/v1", dependencies=[Depends(academic_access.require_academic)])
    app.include_router(academic_access.router, prefix="/api/v1")
    app.include_router(academic.router, prefix="/api/v1", dependencies=[Depends(academic_access.require_academic)])
    app.include_router(admissions.router, prefix="/api/v1")
    if environ.get("WHATSAPP_PILOT_ENABLED") == "true":
        app.state.whatsapp_cloud = whatsapp_cloud.CloudSettings.from_env()
        app.include_router(whatsapp_pilot.router, prefix="/api/v1")
        if app.state.whatsapp_cloud:
            app.include_router(whatsapp_cloud.router, prefix="/api/v1")
    if environ.get("ACADEMIC_EMAIL_ENABLED") == "true":
        academic_email.transport()
        app.include_router(academic_email.router, prefix="/api/v1")
    return app


app = create_app()
