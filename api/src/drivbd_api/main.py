"""FastAPI application factory and entrypoint for DrivBD API."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from drivbd_api.auth import router as auth_router
from drivbd_api.config import Settings, get_settings
from drivbd_api.db import InMemoryStore, PostgresStore, StoreProtocol
from drivbd_api.notifications import NotificationService
from drivbd_api.routes.curated import router as curated_router
from drivbd_api.routes.jobs import router as jobs_router
from drivbd_api.routes.reports import router as reports_router
from drivbd_api.storage import StorageService


def create_app(
    settings: Settings | None = None,
    store: StoreProtocol | None = None,
    storage: StorageService | None = None,
    notifications: NotificationService | None = None,
) -> FastAPI:
    """Create and configure the DrivBD FastAPI application."""
    cfg = settings or get_settings()
    if store is None:
        if cfg.database_url:
            store = PostgresStore(cfg.database_url)
            store.ensure_schema()
        else:
            store = InMemoryStore()

    app = FastAPI(
        title="DrivBD API",
        version="0.1.0",
        description="Backend API for DrivBD Bangladesh map builder for BeamNG.drive",
    )

    app.state.settings = cfg
    app.state.store = store
    app.state.storage = storage or StorageService(cfg)
    app.state.notifications = notifications or NotificationService(cfg)

    origins = list(
        dict.fromkeys(
            [
                cfg.frontend_url,
                "http://localhost:5173",
                "http://127.0.0.1:5173",
                "http://localhost:3000",
                "http://127.0.0.1:3000",
            ]
        )
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "database": "postgres" if isinstance(store, PostgresStore) else "memory",
            "storage": "r2" if app.state.storage.use_r2 else "local",
        }

    app.include_router(auth_router)
    app.include_router(jobs_router)
    app.include_router(reports_router)
    app.include_router(curated_router)

    return app


app = create_app()
