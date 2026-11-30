"""Routes sub-package for the FastAPI application."""

from api.routes.diagnose import router as diagnose_router

__all__ = ["diagnose_router"]
