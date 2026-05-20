import httpx
from app.config import GITHUB_TOKEN

GITHUB_API_BASE = "https://api.github.com"

HEADERS = {
    "Authorization": f"Bearer {GITHUB_TOKEN}",
    "Accept": "application/vnd.github.v3+json",
    "X-GitHub-Api-Version": "2022-11-28",
}


async def get_pr_files(owner: str, repo: str, pr_number: int) -> list[dict]:
    """
    Fetch list of changed files for a given PR.
    Returns a list of file objects with filename, status, and patch (diff).
    """
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/pulls/{pr_number}/files"
    all_files = []
    params = {"per_page": 100, "page": 1}

    async with httpx.AsyncClient() as client:
        while True:
            response = await client.get(url, headers=HEADERS, params=params)
            response.raise_for_status()
            files_page = response.json()
            
            if not files_page:
                break
                
            all_files.extend(files_page)
            
            if len(files_page) < 100:
                break
                
            params["page"] += 1

    return all_files


async def post_pr_comment(owner: str, repo: str, pr_number: int, body: str) -> dict:
    """
    Post a review comment on the PR (as a general issue comment).
    """
    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues/{pr_number}/comments"

    async with httpx.AsyncClient() as client:
        response = await client.post(url, headers=HEADERS, json={"body": body})
        response.raise_for_status()
        return response.json()
