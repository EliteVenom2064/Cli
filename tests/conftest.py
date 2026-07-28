import subprocess
from pathlib import Path

import pytest

from git_tidy.git import Git


class Repo:
    """A throwaway git repository used as a test fixture."""

    def __init__(self, path: Path):
        self.path = path
        self.git = Git(path)

    def run(self, *args: str) -> str:
        return self.git.run(*args)

    def commit(self, filename: str, content: str = 'x', message: str = 'commit') -> str:
        (self.path / filename).write_text(content)
        self.run('add', filename)
        self.run('commit', '-m', message)
        return self.run('rev-parse', 'HEAD').strip()

    def branch(self, name: str, start_point: str = 'HEAD') -> None:
        self.run('branch', name, start_point)

    def checkout(self, name: str) -> None:
        self.run('checkout', name)

    def set_commit_date(self, ref: str, iso_date: str) -> None:
        """Rewrite the tip of `ref` so its committer date is `iso_date`."""
        current = self.git.current_branch()
        self.run('checkout', ref)
        subprocess.run(
            ['git', 'commit', '--amend', '--no-edit', '--date', iso_date],
            cwd=self.path,
            check=True,
            capture_output=True,
            env={
                'PATH': '/usr/bin:/bin',
                'GIT_COMMITTER_DATE': iso_date,
                'GIT_COMMITTER_NAME': 'Test',
                'GIT_COMMITTER_EMAIL': 'test@example.com',
                'GIT_AUTHOR_NAME': 'Test',
                'GIT_AUTHOR_EMAIL': 'test@example.com',
                'HOME': str(self.path),
            },
        )
        if current:
            self.run('checkout', current)


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    path = tmp_path / 'repo'
    path.mkdir()
    subprocess.run(['git', 'init', '-q', '-b', 'main', str(path)], check=True)
    fixture = Repo(path)
    fixture.run('config', 'user.name', 'Test')
    fixture.run('config', 'user.email', 'test@example.com')
    fixture.run('config', 'commit.gpgsign', 'false')
    fixture.commit('README.md', 'hello', 'initial commit')
    return fixture
