import subprocess
from pathlib import Path

import pytest

from jejune_cli.components.containers.repository_relation import RepositoryRelation


def git(directory: Path, *arguments: str) -> str:
    return subprocess.run(
        [
            "git",
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.org",
            "-C",
            str(directory),
            *arguments,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def commit(directory: Path, name: str) -> None:
    (directory / name).write_text(name)
    git(directory, "add", name)
    git(directory, "commit", "-m", name)


@pytest.fixture
def clones(tmp_path):
    """An origin with one commit, the clone of the user and the aligned clone."""
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q")
    commit(origin, "first")
    work = tmp_path / "work"
    remote = tmp_path / "remote"
    for clone in (work, remote):
        subprocess.run(
            ["git", "clone", "-q", str(origin), str(clone)],
            check=True,
            capture_output=True,
        )
    return origin, work, remote


def realign(remote: Path) -> None:
    git(remote, "fetch", "-q", "origin")
    git(remote, "reset", "-q", "--hard", "FETCH_HEAD")


def test_clones_on_the_same_commit_are_in_sync(clones):
    _, work, remote = clones
    assert RepositoryRelation.between(work, remote) == RepositoryRelation.IN_SYNC


def test_a_clone_missing_commits_of_its_remote_is_behind(clones):
    origin, work, remote = clones
    commit(origin, "second")
    realign(remote)
    assert RepositoryRelation.between(work, remote) == RepositoryRelation.BEHIND


def test_a_clone_holding_commits_the_remote_does_not_is_ahead(clones):
    _, work, remote = clones
    commit(work, "local")
    assert RepositoryRelation.between(work, remote) == RepositoryRelation.AHEAD


def test_a_clone_with_its_own_commits_and_missing_some_is_diverged(clones):
    origin, work, remote = clones
    commit(work, "local")
    commit(origin, "second")
    realign(remote)
    assert RepositoryRelation.between(work, remote) == RepositoryRelation.DIVERGED


def test_the_work_clone_is_not_written(clones):
    origin, work, remote = clones
    commit(origin, "second")
    realign(remote)
    (work / "untracked.txt").write_text("work in progress")
    before = git(work, "status", "--porcelain=v1"), git(work, "rev-parse", "HEAD")
    RepositoryRelation.between(work, remote)
    after = git(work, "status", "--porcelain=v1"), git(work, "rev-parse", "HEAD")
    assert before == after
