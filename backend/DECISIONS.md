# AI PR Reviewer — Key Decisions Log

> **Purpose**: Reference this file before changing any core logic.
> Each decision records *what* was chosen, *why*, and *what NOT to do*.

---

## D-01 · No task queues — use FastAPI `BackgroundTasks`

- **Decision**: Run PR review pipeline in `BackgroundTasks`, not Celery/Redis/RQ.
- **Why**: GitHub requires a webhook response in <10s. Review takes longer. `BackgroundTasks` handles this with zero infrastructure.
- **Do NOT**: Add Redis, Celery, or any external broker unless explicitly requested.

---

## D-02 · Read raw request body before `.json()` in webhook handler

- **Decision**: Always call `await request.body()` first, then parse JSON separately.
- **Why**: HMAC signature verification needs the raw bytes. Calling `.json()` first consumes the stream and makes raw bytes unavailable.
- **Do NOT**: Reorder these two calls or parse JSON before signature verification.

---

## D-03 · Webhook signature bypass when `GITHUB_WEBHOOK_SECRET` is empty

- **Decision**: If `GITHUB_WEBHOOK_SECRET` is unset/empty, skip verification and log a WARNING.
- **Why**: Dev/local testing without setting up a matching secret on both sides.
- **Do NOT**: Silently bypass in production. The WARNING log is intentional.
- **Production rule**: Always set a real secret in `.env` and on GitHub webhook config.

---

## D-04 · `.env` comments must be on their own line

- **Decision**: Never use inline comments (e.g. `KEY=value  # comment`) in `.env`.
- **Why**: `python-dotenv` can read inline comments as part of the value, causing silent misconfigurations (confirmed bug: caused a 401 loop).
- **Do NOT**: Add `# comments` at the end of any `.env` value line.

---

## D-05 · GitHub PR files fetched with `per_page=100` via `params` dict

- **Decision**: Pass `params={"per_page": 100}` to `httpx` — not hardcoded in the URL string.
- **Why**: `httpx` handles encoding via `params`. Hardcoding in URL string risks duplication bugs.
- **Limit**: GitHub caps this endpoint at 300 files total, 100 per page. Pagination not implemented yet.

---

## D-06 · Per-file diff truncation at 3000 characters

- **Decision**: Each file's patch is truncated to 3000 chars before being sent to AI.
- **Why**: Prevents token blowout on large PRs. ~3000 chars ≈ 750 tokens per file.
- **Trade-off**: Very large files get partial review. Acceptable for MVP.
- **Do NOT**: Remove truncation without adding a token budget strategy.

---

## D-07 · AI review uses `temperature=0.2`, `max_output_tokens=1500`

- **Decision**: Low temperature for consistent, focused output. 1500 token cap on response.
- **Why**: PR reviews should be deterministic and concise, not creative.
- **Gemini**: Set via `GenerationConfig(temperature=0.2, max_output_tokens=1500)` on `GenerativeModel`.
- **Do NOT**: Raise temperature above 0.4 for review tasks.

---

## D-08 · Gemini client timeout — relies on SDK default (60s effective)

- **Decision**: `google-generativeai` SDK does not expose a simple `timeout=` on the client constructor like OpenAI did. Timeout is handled internally by the gRPC/HTTP transport.
- **Why**: 60s was set previously for OpenAI. Gemini's default transport timeout is acceptable for MVP.
- **Future**: Can set per-request timeout via `request_options={"timeout": 60}` in `generate_content_async()` if needed.
- **Do NOT**: Assume requests will always complete quickly — background task logging (D-10) catches hangs.

---

## D-09 · Empty/None AI response returns a fallback warning string

- **Decision**: If `response.text` is `None`, empty, or whitespace-only, return a user-visible warning message.
- **Why**: Prevents a `None` from being posted as a blank PR comment or crashing downstream code.
- **Gemini**: Uses `response.text` (not `response.choices[0].message.content` like OpenAI).
- **Fallback text**: `"⚠️ AI review returned empty content. Please review this PR manually."`

---

## D-10 · Background task failures logged with `logger.exception()`

- **Decision**: Wrap `handle_pr_review()` body in `try/except Exception` and call `logger.exception()`.
- **Why**: `BackgroundTasks` silently swallows exceptions. `logger.exception()` auto-attaches full traceback without passing `exc_info=True`.
- **Do NOT**: Use `logger.error(str(e))` — loses the traceback. Do NOT re-raise (would be swallowed anyway).

---

## D-11 · Webhook handles `opened`, `reopened`, `synchronize` PR actions only

- **Decision**: Trigger review only on these three `pull_request` actions.
- **Why**: `synchronize` = new commits pushed to an existing PR. `labeled`, `closed`, etc. are intentionally ignored.
- **Do NOT**: Trigger on `closed` or `merged` — no diff to review.

---

## D-12 · PR review posted as a general issue comment, not a formal GitHub review

- **Decision**: Use `POST /repos/{owner}/{repo}/issues/{pr_number}/comments` (issue comment), not the Reviews API.
- **Why**: Simpler — no review session state, no `APPROVE`/`REQUEST_CHANGES` complexity for MVP.
- **Future**: Can be upgraded to GitHub Reviews API for inline file comments later.

---

## D-13 · ~~Gemini integration pending~~ → COMPLETED

- **Decision**: OpenAI fully replaced by `google-generativeai 0.8.6` with `gemini-2.5-flash`.
- **Status**: ✅ Done. `openai` package left in venv but no longer imported anywhere.
- **Env var**: `GEMINI_API_KEY` replaces `OPENAI_API_KEY`. `GEMINI_MODEL` replaces `OPENAI_MODEL`.

---

## D-14 · Use `google-genai` (new SDK), NOT `google-generativeai` (deprecated)

- **Decision**: Import from `google.genai`, not `google.generativeai`.
- **Why**: `google-generativeai` is fully deprecated and receives no updates. `google-genai 2.4.0` is the official replacement.
- **Client**: `genai.Client(api_key=...)` — single client, reused at module level.
- **Async call**: `await client.aio.models.generate_content(model=..., contents=..., config=...)`
- **Config**: `types.GenerateContentConfig(system_instruction=..., temperature=..., max_output_tokens=...)` — carries system prompt + generation params in one object.
- **Do NOT**: Import `google.generativeai` — it will emit deprecation warnings and eventually break.
- **Do NOT**: Use `model.generate_content_async()` — that was the old SDK pattern.

---

*Last updated: 2026-05-20 — Switched to google-genai 2.4.0 (D-14)*
