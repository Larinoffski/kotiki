"""ASGI application entry point."""

from fastapi import FastAPI

app = FastAPI()


@app.get("/healthz")
async def health_check() -> dict[str, str]:
    """Report that the application process is ready to serve requests."""
    return {"status": "ok"}
