"""MerchantShield FastAPI application entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .config import settings
from .database import SessionLocal, database_name, init_db
from .routes import router
from .services.demo_service import seed_demo_data

logger = logging.getLogger("merchantshield")


def create_app(database_url: str | None = None, auto_seed: bool | None = None) -> FastAPI:
    active_url = database_url or settings.database_url
    should_seed = settings.auto_seed_demo if auto_seed is None else auto_seed

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        init_db(active_url)
        if should_seed:
            session = SessionLocal()
            try:
                seed_demo_data(session)
            except Exception:
                session.rollback()
                logger.exception(
                    "Demo data could not be seeded; the API will continue with an empty database."
                )
            finally:
                session.close()
        yield

    application = FastAPI(
        title=settings.app_name,
        version=settings.version,
        description=(
            "Decision-support API combining e-commerce orders, payouts, refunds, expenses, and inventory "
            "to explain true profit, cash-flow risk, and review-worthy activity."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    application.add_middleware(GZipMiddleware, minimum_size=1000)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(router)

    @application.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {
            "service": settings.app_name,
            "version": settings.version,
            "documentation": "/docs",
            "health": "/health",
        }

    @application.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "service": settings.app_name,
            "version": settings.version,
            "database": database_name(),
        }

    return application


app = create_app()


__all__ = ["app", "create_app"]
