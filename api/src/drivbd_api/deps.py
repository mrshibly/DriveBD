"""FastAPI dependency helpers reading initialized services from app.state."""

from fastapi import Request

from drivbd_api.config import Settings
from drivbd_api.db import StoreProtocol
from drivbd_api.notifications import NotificationService
from drivbd_api.storage import StorageService


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> StoreProtocol:
    return request.app.state.store


def get_storage(request: Request) -> StorageService:
    return request.app.state.storage


def get_notifications(request: Request) -> NotificationService:
    return request.app.state.notifications
