"""
What this file does: Main FastAPI application entry point that boots the backend server.
Where data comes from: `settings` from `app/core/config.py` and incoming HTTP requests.
What we do: Creates the FastAPI app instance and wires up routes.
What we pass next: Serves API responses back to the Next.js frontend.
"""

from fastapi import FastAPI

from app.api.progress_loader import router as progress_loader_router
from app.core.config import settings

app = FastAPI(title=settings.APP_NAME)
app.include_router(progress_loader_router)
