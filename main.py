"""Main entry point for running the FastAPI server."""

import uvicorn
from src.config import get_settings


def main():
    """Run the FastAPI application."""
    settings = get_settings()

    uvicorn.run(
        "src.api:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.api_reload,
    )


if __name__ == "__main__":
    main()
