"""Thin wrapper around the git CLI."""

import subprocess
from pathlib import Path
from typing import List, Optional, Sequence


class GitError(RuntimeError):
    """A git invocation failed."""

    def __init__(self, args: Sequence[str], returncode: int, stderr: str):
        self.args_run = list(args)
        self.returncode = returncode
        self.stderr = stderr.strip()
        command = ' '.join(['git', *args])
        message = f'`{command}` exited with status {returncode}'
        if self.stderr:
            message = f'{message}: {self.stderr}'
        super().__init__(message)


class NotARepositoryError(GitError):
    """The working directory is not inside a git repository."""


class Git:
    """Runs git commands in a fixed working directory."""

    def __init__(self, cwd: Optional[Path] = None):
        self.cwd = Path(cwd) if cwd is not None else Path.cwd()

    def run(self, *args: str) -> str:
        try:
            completed = subprocess.run(
                ['git', *args],
                cwd=self.cwd,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as exc:
            raise GitError(args, 127, 'git executable not found on PATH') from exc

        if completed.returncode != 0:
            raise GitError(args, completed.returncode, completed.stderr)
        return completed.stdout

    def lines(self, *args: str) -> List[str]:
        return [line for line in self.run(*args).splitlines() if line]

    def require_repository(self) -> None:
        try:
            inside = self.run('rev-parse', '--is-inside-work-tree').strip()
        except GitError as exc:
            raise NotARepositoryError(
                exc.args_run, exc.returncode, f'{self.cwd} is not a git repository'
            ) from exc
        if inside != 'true':
            raise NotARepositoryError(
                ['rev-parse', '--is-inside-work-tree'],
                0,
                f'{self.cwd} is not inside a git work tree',
            )

    def current_branch(self) -> Optional[str]:
        """Branch name, or None when HEAD is detached."""
        name = self.run('rev-parse', '--abbrev-ref', 'HEAD').strip()
        return None if name == 'HEAD' else name

    def branch_exists(self, name: str) -> bool:
        try:
            self.run('show-ref', '--verify', '--quiet', f'refs/heads/{name}')
        except GitError:
            return False
        return True
