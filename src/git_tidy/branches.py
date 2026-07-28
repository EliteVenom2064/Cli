"""Discovery and classification of local branches."""

import fnmatch
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Iterable, List, Optional, Sequence

from .git import Git, GitError

DEFAULT_PROTECTED = ('main', 'master', 'develop', 'release/*')

_FIELD_SEP = '\x1f'
_FORMAT = _FIELD_SEP.join(
    ('%(refname:short)', '%(objectname)', '%(committerdate:unix)', '%(upstream:track)')
)


class Reason(Enum):
    """Why a branch is considered removable."""

    MERGED = 'merged'
    SQUASH_MERGED = 'squash-merged'
    UPSTREAM_GONE = 'upstream-gone'
    STALE = 'stale'

    def __str__(self) -> str:
        return self.value


@dataclass
class Branch:
    name: str
    sha: str
    last_commit: datetime
    upstream_gone: bool
    is_current: bool = False

    def age(self, now: Optional[datetime] = None) -> timedelta:
        now = now or datetime.now(timezone.utc)
        return now - self.last_commit


@dataclass
class Candidate:
    branch: Branch
    reasons: List[Reason] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.branch.name

    @property
    def needs_force(self) -> bool:
        """True when `git branch -d` would refuse the deletion."""
        return Reason.MERGED not in self.reasons


def list_branches(git: Git) -> List[Branch]:
    current = git.current_branch()
    branches = []
    for line in git.lines('for-each-ref', f'--format={_FORMAT}', 'refs/heads/'):
        name, sha, committed, track = line.split(_FIELD_SEP)
        branches.append(
            Branch(
                name=name,
                sha=sha,
                last_commit=datetime.fromtimestamp(int(committed), tz=timezone.utc),
                upstream_gone=track == '[gone]',
                is_current=name == current,
            )
        )
    return branches


def is_merged(git: Git, branch: Branch, base: str) -> bool:
    """True when the branch tip is an ancestor of base."""
    try:
        git.run('merge-base', '--is-ancestor', branch.sha, base)
    except GitError as exc:
        if exc.returncode == 1:
            return False
        raise
    return True


def is_squash_merged(git: Git, branch: Branch, base: str) -> bool:
    """True when every commit on the branch has an equivalent patch in base.

    `git branch --merged` misses squash and rebase merges because the commit
    SHAs differ. `git cherry` compares patch ids instead and prefixes commits
    that have no equivalent in base with '+'.
    """
    commits = git.lines('cherry', base, branch.name)
    if not commits:
        return False
    return all(line.startswith('-') for line in commits)


def is_protected(name: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatch(name, pattern) for pattern in patterns)


def find_candidates(
    git: Git,
    base: str,
    protected: Sequence[str] = DEFAULT_PROTECTED,
    older_than: Optional[timedelta] = None,
    include_unmerged: bool = False,
    now: Optional[datetime] = None,
) -> List[Candidate]:
    """Branches that can be deleted, each with the reasons why.

    A branch qualifies when it is merged, squash-merged, or tracks a deleted
    upstream. With `include_unmerged`, branches that are merely older than
    `older_than` also qualify. `older_than` always acts as an extra filter:
    younger branches are never returned.
    """
    now = now or datetime.now(timezone.utc)
    protected = list(protected)
    candidates = []

    for branch in list_branches(git):
        if branch.is_current or branch.name == base or is_protected(branch.name, protected):
            continue

        stale = older_than is not None and branch.age(now) >= older_than
        if older_than is not None and not stale:
            continue

        reasons = []
        if is_merged(git, branch, base):
            reasons.append(Reason.MERGED)
        elif is_squash_merged(git, branch, base):
            reasons.append(Reason.SQUASH_MERGED)
        if branch.upstream_gone:
            reasons.append(Reason.UPSTREAM_GONE)
        if stale and (reasons or include_unmerged):
            reasons.append(Reason.STALE)

        if reasons:
            candidates.append(Candidate(branch=branch, reasons=reasons))

    candidates.sort(key=lambda candidate: candidate.branch.last_commit)
    return candidates


def delete(git: Git, candidate: Candidate) -> None:
    flag = '-D' if candidate.needs_force else '-d'
    git.run('branch', flag, candidate.name)
