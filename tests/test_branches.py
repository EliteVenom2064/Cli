from datetime import datetime, timedelta, timezone

import pytest

from git_tidy.branches import (
    DEFAULT_PROTECTED,
    Reason,
    delete,
    find_candidates,
    is_protected,
    is_squash_merged,
    list_branches,
)
from git_tidy.git import Git, GitError, NotARepositoryError


def names(candidates):
    return [candidate.name for candidate in candidates]


def test_list_branches_marks_current(repo):
    repo.branch('feature')
    branches = {branch.name: branch for branch in list_branches(repo.git)}
    assert branches['main'].is_current
    assert not branches['feature'].is_current


def test_last_commit_is_timezone_aware_utc(repo):
    # Committer dates are read as unix timestamps: git's iso-strict output uses a
    # 'Z' suffix on newer versions, which datetime.fromisoformat rejects before 3.11.
    branch = list_branches(repo.git)[0]
    assert branch.last_commit.tzinfo == timezone.utc
    assert branch.age(datetime.now(timezone.utc)) < timedelta(minutes=5)


def test_merged_branch_is_a_candidate(repo):
    repo.run('checkout', '-b', 'feature')
    repo.commit('feature.txt')
    repo.checkout('main')
    repo.run('merge', '--no-ff', '-m', 'merge feature', 'feature')

    candidates = find_candidates(repo.git, base='main')
    assert names(candidates) == ['feature']
    assert candidates[0].reasons == [Reason.MERGED]
    assert not candidates[0].needs_force


def test_unmerged_branch_is_left_alone(repo):
    repo.run('checkout', '-b', 'feature')
    repo.commit('feature.txt')
    repo.checkout('main')

    assert find_candidates(repo.git, base='main') == []


def test_squash_merged_branch_is_detected(repo):
    repo.run('checkout', '-b', 'feature')
    repo.commit('feature.txt', 'content')
    repo.checkout('main')
    repo.run('merge', '--squash', 'feature')
    repo.run('commit', '-m', 'squashed feature')

    candidates = find_candidates(repo.git, base='main')
    assert names(candidates) == ['feature']
    assert candidates[0].reasons == [Reason.SQUASH_MERGED]
    # git refuses `branch -d` here, so the tool has to force it.
    assert candidates[0].needs_force


def test_squash_merged_ignores_branch_with_extra_work(repo):
    repo.run('checkout', '-b', 'feature')
    repo.commit('feature.txt', 'content')
    repo.checkout('main')
    repo.run('merge', '--squash', 'feature')
    repo.run('commit', '-m', 'squashed feature')
    repo.checkout('feature')
    repo.commit('later.txt', 'more work')
    repo.checkout('main')

    branch = next(b for b in list_branches(repo.git) if b.name == 'feature')
    assert not is_squash_merged(repo.git, branch, 'main')
    assert find_candidates(repo.git, base='main') == []


def test_current_and_protected_branches_are_never_candidates(repo):
    repo.branch('develop')
    repo.branch('release/1.0')
    repo.branch('chore')
    repo.run('checkout', '-b', 'current')

    # develop and release/* are protected by default, and HEAD is never a candidate.
    assert names(find_candidates(repo.git, base='main')) == ['chore']
    protected = ['chore', *DEFAULT_PROTECTED]
    assert names(find_candidates(repo.git, base='main', protected=protected)) == []


def test_exclude_pattern_is_a_glob(repo):
    repo.branch('wip/one')
    repo.branch('wip/two')
    repo.branch('keep')

    candidates = find_candidates(repo.git, base='main', protected=['wip/*'])
    assert names(candidates) == ['keep']


def test_older_than_filters_young_branches(repo):
    repo.branch('fresh')
    repo.run('checkout', '-b', 'old')
    repo.commit('old.txt')
    repo.set_commit_date('old', '2020-01-01T00:00:00+00:00')
    repo.checkout('main')
    repo.run('merge', '--no-ff', '-m', 'merge old', 'old')

    now = datetime.now(timezone.utc)
    candidates = find_candidates(repo.git, base='main', older_than=timedelta(days=365), now=now)
    assert names(candidates) == ['old']
    assert Reason.STALE in candidates[0].reasons


def test_include_unmerged_requires_staleness_to_match(repo):
    repo.run('checkout', '-b', 'abandoned')
    repo.commit('abandoned.txt')
    repo.set_commit_date('abandoned', '2020-01-01T00:00:00+00:00')
    repo.checkout('main')

    assert find_candidates(repo.git, base='main', older_than=timedelta(days=365)) == []

    candidates = find_candidates(
        repo.git, base='main', older_than=timedelta(days=365), include_unmerged=True
    )
    assert names(candidates) == ['abandoned']
    assert candidates[0].reasons == [Reason.STALE]
    assert candidates[0].needs_force


def test_candidates_are_sorted_oldest_first(repo):
    repo.branch('a')
    repo.branch('b')
    repo.run('checkout', 'a')
    repo.commit('a.txt')
    repo.set_commit_date('a', '2021-06-01T00:00:00+00:00')
    repo.checkout('main')
    repo.run('merge', '--no-ff', '-m', 'merge a', 'a')

    candidates = find_candidates(repo.git, base='main')
    assert names(candidates) == ['a', 'b']


def test_branch_with_deleted_upstream_is_a_candidate(repo, tmp_path):
    remote = tmp_path / 'remote.git'
    repo.run('init', '--bare', '-q', str(remote))
    repo.run('remote', 'add', 'origin', str(remote))
    repo.run('push', '-q', '-u', 'origin', 'main')
    repo.run('checkout', '-b', 'feature')
    repo.commit('feature.txt')
    repo.run('push', '-q', '-u', 'origin', 'feature')
    repo.checkout('main')
    repo.run('push', '-q', 'origin', '--delete', 'feature')
    repo.run('fetch', '-q', '--prune', 'origin')

    candidates = find_candidates(repo.git, base='main')
    assert names(candidates) == ['feature']
    # Unmerged, so the only reason is the vanished upstream, and -D is required.
    assert candidates[0].reasons == [Reason.UPSTREAM_GONE]
    assert candidates[0].needs_force


def test_delete_removes_the_branch(repo):
    repo.run('checkout', '-b', 'feature')
    repo.commit('feature.txt')
    repo.checkout('main')
    repo.run('merge', '--squash', 'feature')
    repo.run('commit', '-m', 'squashed')

    candidate = find_candidates(repo.git, base='main')[0]
    delete(repo.git, candidate)
    assert not repo.git.branch_exists('feature')


def test_unknown_base_propagates_a_git_error(repo):
    repo.branch('feature')
    with pytest.raises(GitError) as excinfo:
        find_candidates(repo.git, base='nonexistent')
    assert 'nonexistent' in str(excinfo.value)


def test_require_repository_rejects_plain_directory(tmp_path):
    with pytest.raises(NotARepositoryError):
        Git(tmp_path).require_repository()


def test_is_protected_matches_globs():
    assert is_protected('release/1.2', ['release/*'])
    assert not is_protected('feature/x', ['release/*'])
