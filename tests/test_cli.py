import argparse
from datetime import timedelta

import pytest

from git_tidy.cli import main, parse_duration


@pytest.fixture
def merged_repo(repo):
    repo.run('checkout', '-b', 'feature')
    repo.commit('feature.txt')
    repo.checkout('main')
    repo.run('merge', '--no-ff', '-m', 'merge feature', 'feature')
    return repo


@pytest.mark.parametrize(
    ('text', 'expected'),
    [
        ('30', timedelta(days=30)),
        ('30d', timedelta(days=30)),
        ('2w', timedelta(days=14)),
        ('6m', timedelta(days=180)),
        ('1y', timedelta(days=365)),
        (' 7D ', timedelta(days=7)),
    ],
)
def test_parse_duration(text, expected):
    assert parse_duration(text) == expected


@pytest.mark.parametrize('text', ['', 'soon', '5x', '-3d', 'd'])
def test_parse_duration_rejects_garbage(text):
    with pytest.raises(argparse.ArgumentTypeError):
        parse_duration(text)


def test_dry_run_is_the_default(merged_repo, capsys):
    exit_code = main(['-C', str(merged_repo.path), '--base', 'main'])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert 'feature' in out
    assert 'Dry run' in out
    assert merged_repo.git.branch_exists('feature')


def test_delete_with_yes_removes_branches(merged_repo, capsys):
    exit_code = main(['-C', str(merged_repo.path), '--base', 'main', '--delete', '--yes'])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert 'Deleted feature' in out
    assert not merged_repo.git.branch_exists('feature')


def test_delete_aborts_when_confirmation_is_declined(merged_repo, capsys, monkeypatch):
    monkeypatch.setattr('builtins.input', lambda: 'n')

    exit_code = main(['-C', str(merged_repo.path), '--base', 'main', '--delete'])

    assert exit_code == 1
    assert 'Aborted.' in capsys.readouterr().out
    assert merged_repo.git.branch_exists('feature')


def test_delete_proceeds_when_confirmation_is_accepted(merged_repo, monkeypatch):
    monkeypatch.setattr('builtins.input', lambda: 'y')

    assert main(['-C', str(merged_repo.path), '--base', 'main', '--delete']) == 0
    assert not merged_repo.git.branch_exists('feature')


def test_nothing_to_tidy(repo, capsys):
    assert main(['-C', str(repo.path), '--base', 'main']) == 0
    assert 'Nothing to tidy.' in capsys.readouterr().out


def test_missing_base_reports_an_error(merged_repo, capsys):
    exit_code = main(['-C', str(merged_repo.path), '--base', 'nope'])

    assert exit_code == 2
    assert 'git-tidy:' in capsys.readouterr().err


def test_non_repository_reports_an_error(tmp_path, capsys):
    exit_code = main(['-C', str(tmp_path)])

    assert exit_code == 2
    assert 'not a git repository' in capsys.readouterr().err


def test_include_unmerged_requires_older_than(merged_repo):
    with pytest.raises(SystemExit) as excinfo:
        main(['-C', str(merged_repo.path), '--include-unmerged'])
    assert excinfo.value.code == 2


def test_exclude_protects_a_branch(merged_repo, capsys):
    exit_code = main(['-C', str(merged_repo.path), '--base', 'main', '--exclude', 'feat*'])

    assert exit_code == 0
    assert 'Nothing to tidy.' in capsys.readouterr().out
