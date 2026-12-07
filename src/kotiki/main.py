"""ASGI application entry point."""

import os

from fastapi import FastAPI

from kotiki.config import BoardSettings

app = FastAPI()
app.state.board_settings = BoardSettings.from_environment(os.environ)


@app.get("/healthz")
async def health_check() -> dict[str, str]:
    """Report that the application process is ready to serve requests."""
    return {"status": "ok"}
