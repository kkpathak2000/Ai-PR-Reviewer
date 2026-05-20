import hashlib
import hmac
import logging

from fastapi import APIRouter, Request, HTTPException, BackgroundTasks

from app.config import GITHUB_WEBHOOK_SECRET
from app.services.pr_review import handle_pr_review

router = APIRouter()
logger = logging.getLogger(__name__)


def verify_github_signature(payload_bytes: bytes, signature_header: str | None) -> bool:
    """
    Validate the GitHub webhook HMAC-SHA256 signature.
    Skip validation if GITHUB_WEBHOOK_SECRET is not configured (dev mode).
    """
    if not GITHUB_WEBHOOK_SECRET:
        logger.warning("GITHUB_WEBHOOK_SECRET not set — skipping signature verification (dev mode)")
        return True

    if not signature_header or not signature_header.startswith("sha256="):
        return False

    mac = hmac.new(
        GITHUB_WEBHOOK_SECRET.encode(),
        payload_bytes,
        hashlib.sha256
    )
    expected = "sha256=" + mac.hexdigest()

    return hmac.compare_digest(expected, signature_header)


@router.post("/github-webhook")
async def github_webhook(request: Request, background_tasks: BackgroundTasks):
    """
    Receives GitHub webhook events and triggers AI PR review on opened/reopened PRs.
    """
    # Read raw bytes for signature verification BEFORE parsing JSON
    payload_bytes = await request.body()

    # Validate webhook signature
    signature = request.headers.get("X-Hub-Signature-256")
    if not verify_github_signature(payload_bytes, signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    # Only handle pull_request events
    event_type = request.headers.get("X-GitHub-Event", "")
    if event_type != "pull_request":
        logger.info(f"Ignoring event type: {event_type}")
        return {"status": "ignored", "reason": f"Event '{event_type}' not handled"}

    payload = await request.json()

    # Only trigger review on PR open or reopen (not close, sync label, etc.)
    action = payload.get("action", "")
    if action not in ("opened", "reopened", "synchronize"):
        logger.info(f"Ignoring PR action: {action}")
        return {"status": "ignored", "reason": f"PR action '{action}' not handled"}

    # Extract PR metadata
    pr = payload.get("pull_request", {})
    repo = payload.get("repository", {})

    owner = repo.get("owner", {}).get("login", "")
    repo_name = repo.get("name", "")
    pr_number = pr.get("number")
    pr_title = pr.get("title", "")
    pr_body = pr.get("body", "") or ""

    if not all([owner, repo_name, pr_number]):
        raise HTTPException(status_code=422, detail="Could not parse PR data from payload")

    # Run the review in the background — respond to GitHub immediately (< 10s requirement)
    background_tasks.add_task(
        handle_pr_review,
        owner=owner,
        repo=repo_name,
        pr_number=pr_number,
        pr_title=pr_title,
        pr_body=pr_body,
    )

    logger.info(f"Queued review for PR #{pr_number}: {pr_title}")
    return {"status": "accepted", "pr_number": pr_number, "repo": f"{owner}/{repo_name}"}