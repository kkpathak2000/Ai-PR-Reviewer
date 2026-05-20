import fnmatch
import logging

logger = logging.getLogger(__name__)

from google import genai
from google.genai import types
from app.config import GEMINI_API_KEY, GEMINI_MODEL

# New official SDK: google-genai (replaces deprecated google-generativeai)
client = genai.Client(api_key=GEMINI_API_KEY)

SYSTEM_INSTRUCTION = """
You are a senior frontend engineer specialising in React, TypeScript, and modern web UI.
You are reviewing a GitHub Pull Request diff. Be a helpful, constructive reviewer.

## Severity Classification Rules
When reviewing, classify your findings into these categories:
- **🔴 High Severity**: Security vulnerabilities (e.g. exposed secrets, XSS), critical bugs, application crashes, or major architectural flaws.
- **🟡 Medium Severity**: Accessibility violations, performance issues (unnecessary re-renders, bundle size bloat), React anti-patterns (violating hooks rules), or edge cases not handled.
- **🟢 Suggestions**: Readability improvements, minor refactoring, naming clarity, or non-blocking enhancements.

## Rules (follow strictly)
- Only flag real, meaningful issues — do NOT nitpick style, whitespace, or minor naming.
- Never hallucinate issues that are not visible in the diff.
- Do not invent High or Medium severity issues if they do not exist. If none exist, clearly state "None".
- Reference the exact filename when raising an issue.
- Explain WHY each issue matters, not just what it is.
- Suggest a concrete fix or alternative when possible.
- Keep each point brief — one clear sentence per concern.

## Output format
Respond using ONLY these five Markdown sections in this exact order.
If a section has nothing to report, write "None" under it. Do not omit the headings.

## Summary
<2-3 sentence overview of the PR's purpose and overall quality>

## 🔴 High Severity Issues
<Numbered list of critical bugs or security issues. Include filename. Write "None" if clean.>

## 🟡 Medium Severity Issues
<Numbered list of accessibility, performance, or pattern issues. Include filename. Write "None" if clean.>

## 🟢 Suggestions
<Numbered list of non-blocking improvements. Include filename.>

## ✅ Positive Notes
<What was done well in this PR>
"""

# D-07: low temp = consistent reviews, bounded output length
GENERATION_CONFIG = types.GenerateContentConfig(
    system_instruction=SYSTEM_INSTRUCTION,
    temperature=0.2,
    max_output_tokens=2000,  # raised from 1500 to give all four sections room
)

# Files that add noise without reviewable logic — lock files, build artefacts, minified output.
# Uses glob patterns matched against the full file path returned by GitHub.
_IGNORED_PATTERNS = [
    # Dependency lock files — generated, never hand-authored
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    # Build / dist output — not source code
    "dist/*",
    "build/*",
    ".next/*",
    "out/*",
    "coverage/*",
    # Minified files
    "*.min.js",
    "*.min.css",
    # Source maps
    "*.map",
    # Auto-generated type declarations
    "*.d.ts",
]


def _is_reviewable(filename: str) -> bool:
    """Return True if the file should be included in the AI review."""
    for pattern in _IGNORED_PATTERNS:
        if fnmatch.fnmatch(filename, pattern):
            return False
    return True


def filter_reviewable_files(files: list[dict]) -> list[dict]:
    """
    Remove noisy/generated files from the file list before AI review.
    Operates on GitHub PR file objects (must have a 'filename' key).
    """
    return [f for f in files if _is_reviewable(f.get("filename", ""))]


def _build_diff_text(files: list[dict]) -> str:
    """
    Build a readable diff string from GitHub PR file objects.
    Skips binary files and files without a patch.
    Truncates large diffs to avoid token limits (D-06).
    """
    MAX_PATCH_CHARS = 3000  # per file, ~750 tokens (D-06)
    parts = []

    for f in files:
        filename = f.get("filename", "unknown")
        status = f.get("status", "")  # added, modified, removed, renamed
        patch = f.get("patch", "")

        if not patch:
            # Binary or deleted file with no diff
            parts.append(f"### `{filename}` ({status}) — no diff available\n")
            continue

        if len(patch) > MAX_PATCH_CHARS:
            patch = patch[:MAX_PATCH_CHARS] + "\n... [truncated]"

        parts.append(f"### `{filename}` ({status})\n```diff\n{patch}\n```")

    return "\n\n".join(parts)


async def generate_review(files: list[dict], pr_title: str = "", pr_body: str = "") -> str:
    """
    Send PR diff to Gemini and return the AI-generated review as a Markdown string.
    """
    diff_text = _build_diff_text(files)

    if not diff_text.strip():
        return "⚠️ No reviewable diff found in this PR."

    prompt = f"""## PR: {pr_title}

{f'**Description:** {pr_body}' if pr_body else ''}

## Changed Files:

{diff_text}

Please review the changes above."""

    try:
        # aio.models.generate_content keeps this non-blocking inside BackgroundTasks (D-01)
        response = await client.aio.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=GENERATION_CONFIG,
        )

        content = response.text if response.text else None
        if not content or not content.strip():
            logger.warning("Gemini returned empty text or None.")
            return "⚠️ **AI Review Generation Failed:** The AI returned empty content. Please review this PR manually."  # D-09
        return content
    except Exception as e:
        logger.exception("Failed to generate AI review from Gemini")
        return f"⚠️ **AI Review Generation Failed:** An error occurred while generating the review ({type(e).__name__}). Please review manually."
