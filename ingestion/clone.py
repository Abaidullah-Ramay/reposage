"""
Repo cloning/pulling logic for the ingestion pipeline.

Clones a GitHub repo into a local cache directory, or pulls the latest
changes if it's already been cloned before.
"""

from pathlib import Path

from git import Repo, GitCommandError

CACHE_DIR = Path("repos_cache")


def repo_name_from_url(repo_url: str) -> str:
    """
    Extract a filesystem-safe repo name from a GitHub URL.

    :param repo_url: HTTPS URL of the GitHub repo, e.g.
        "https://github.com/owner/my-repo" or "...my-repo.git".
    :return: The repo name with any trailing ".git" removed.
    """
    name = repo_url.rstrip("/").split("/")[-1]
    return name.removesuffix(".git")


def clone_or_pull_repo(repo_url: str, cache_dir: Path = CACHE_DIR) -> Path:
    """
    Clone a repo into `cache_dir` if it doesn't exist yet, otherwise pull
    the latest changes. Returns the local path to the repo.

    :param repo_url: HTTPS URL of the GitHub repo to clone.
    :param cache_dir: Directory under which repos are cached.
    :return: Local filesystem path to the cloned repo.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    local_path = cache_dir / repo_name_from_url(repo_url)

    if local_path.exists():
        try:
            Repo(local_path).remotes.origin.pull()
        except GitCommandError:
            # Local copy may have diverged or be dirty — fall back to
            # whatever is already on disk rather than failing the whole run.
            pass
    else:
        Repo.clone_from(repo_url, local_path, depth=100)

    return local_path


def get_recent_commit_messages(local_path: Path, n: int = 50) -> list[dict]:
    """
    Retrieve the `n` most recent commit messages from a local repo.

    :param local_path: Local filesystem path to the cloned repo.
    :param n: Number of recent commits to retrieve.
    :return: List of dicts with `hexsha`, `message`, and `author` keys.
    """
    repo = Repo(local_path)
    commits = list(repo.iter_commits(max_count=n))
    return [
        {"hexsha": c.hexsha[:8], "message": c.message.strip(), "author": str(c.author)}
        for c in commits
    ]
