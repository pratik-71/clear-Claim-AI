"""
What this file does: Main FastAPI application entry point that boots the backend server.
Where data comes from: `settings` from `app/core/config.py` and incoming HTTP requests.
What we do: Creates the FastAPI app instance and wires up routes.
What we pass next: Serves API responses back to the Next.js frontend.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.claim_audit import router as claim_audit_router
from app.api.progress_loader import router as progress_loader_router
from app.core.config import settings

app = FastAPI(title=settings.APP_NAME)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(progress_loader_router)
app.include_router(claim_audit_router)


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    """Liveness endpoint used by Docker, load tests, and monitoring."""
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "environment": settings.ENVIRONMENT,
    }
