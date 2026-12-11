"""How a clone of the user (JEJUNE_ROOT_DIR) stands relative to its remote HEAD."""

import subprocess
from pathlib import Path


class RepositoryRelation:
    """The relation between the HEAD of a work clone and the HEAD of an aligned
    clone of its remote (in .jejune/tmp).

    Both clones are only read: `git rev-parse`, `git cat-file` and `git
    merge-base` write nothing, so the work clone is never touched."""

    IN_SYNC = "in-sync"
    BEHIND = "behind"
    AHEAD = "ahead"
    DIVERGED = "diverged"

    @staticmethod
    def head_sha(clone: Path) -> str:
        return subprocess.run(
            ["git", "-C", str(clone), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    @staticmethod
    def is_ancestor(clone: Path, ancestor: str, descendant: str) -> bool:
        """*ancestor* is an ancestor of *descendant* in *clone*. False too when a
        commit is unknown to *clone*: that is the meaning wanted here."""
        return (
            subprocess.run(
                ["git", "-C", str(clone), "merge-base", "--is-ancestor"]
                + [ancestor, descendant],
                capture_output=True,
            ).returncode
            == 0
        )

    @classmethod
    def between(cls, work_clone: Path, remote_clone: Path) -> str:
        """IN_SYNC, BEHIND (strictly: no local commit), AHEAD or DIVERGED, of
        *work_clone* relative to *remote_clone*, the history of which is complete."""
        work_head = cls.head_sha(work_clone)
        remote_head = cls.head_sha(remote_clone)
        if work_head == remote_head:
            return cls.IN_SYNC
        if cls.is_ancestor(remote_clone, work_head, remote_head):
            return cls.BEHIND
        if cls.is_ancestor(work_clone, remote_head, work_head):
            return cls.AHEAD
        return cls.DIVERGED
