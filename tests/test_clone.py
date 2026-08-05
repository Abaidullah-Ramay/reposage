"""Unit tests for ingestion/clone.py (pure functions only — no network)."""

from ingestion.clone import repo_name_from_url


def test_repo_name_from_url_strips_git_suffix():
    assert repo_name_from_url("https://github.com/owner/my-repo.git") == "my-repo"


def test_repo_name_from_url_without_git_suffix():
    assert repo_name_from_url("https://github.com/owner/my-repo") == "my-repo"


def test_repo_name_from_url_trailing_slash():
    assert repo_name_from_url("https://github.com/owner/my-repo/") == "my-repo"
