import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import validate_config
from app.routes.github_webhook import router as github_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting AI PR Reviewer...")
    validate_config()
    logger.info("Configuration validated successfully")
    yield
    # Shutdown (nothing to clean up)
    logger.info("Shutting down AI PR Reviewer")


app = FastAPI(
    title="AI PR Reviewer",
    description="Automatically reviews GitHub Pull Requests using OpenAI",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(github_router)


@app.get("/")
async def home():
    return {"message": "AI PR Reviewer Backend Running", "status": "ok"}


@app.get("/health")
async def health():
    return {"status": "healthy"}