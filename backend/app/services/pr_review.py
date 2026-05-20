import logging
from app.github.client import get_pr_files, post_pr_comment
from app.ai.reviewer import generate_review, filter_reviewable_files

logger = logging.getLogger(__name__)


async def handle_pr_review(owner: str, repo: str, pr_number: int, pr_title: str, pr_body: str):
    """
    Orchestrates the full PR review flow:
    1. Fetch changed files from GitHub
    2. Generate AI review via OpenAI
    3. Post the review as a comment on the PR
    """
    logger.info(f"Starting review for PR #{pr_number} in {owner}/{repo}")

    try:
        # Step 1: Fetch PR diff files
        files = await get_pr_files(owner, repo, pr_number)
        total_fetched = len(files)
        logger.info(f"Fetched {total_fetched} changed file(s)")

        # Step 1b: Filter out noisy/generated files before AI review
        reviewable = filter_reviewable_files(files)
        filtered_out = total_fetched - len(reviewable)
        logger.info(f"Filtered out {filtered_out} file(s) — sending {len(reviewable)} to AI")

        # Step 2: Generate review
        review_text = await generate_review(reviewable, pr_title=pr_title, pr_body=pr_body)
        logger.info("AI review generated successfully")

        # Step 3: Format and post comment
        comment_body = (
            "# 🤖 AI PR Review\n\n"
            f"{review_text}\n\n"
            "---\n"
            "*AI-generated review powered by Gemini 2.5 Flash · "
            "Always verify suggestions before applying.*"
        )
        await post_pr_comment(owner, repo, pr_number, comment_body)
        logger.info(f"Review comment posted to PR #{pr_number}")

    except Exception as e:
        logger.exception(f"Failed to process review for PR #{pr_number} in {owner}/{repo}")
        
        # Best-effort attempt to notify the PR author that the review failed
        try:
            error_body = (
                f"## ⚠️ AI PR Review Failed\n\n"
                f"An internal error occurred while processing this PR (`{type(e).__name__}`).\n"
                f"Please check the server logs for details."
            )
            await post_pr_comment(owner, repo, pr_number, error_body)
        except Exception:
            logger.exception("Also failed to post the error comment to GitHub.")
