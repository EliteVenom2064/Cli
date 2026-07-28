"""Command line interface for git-tidy."""

import argparse
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional, Sequence, TextIO

from . import __version__
from .branches import DEFAULT_PROTECTED, Candidate, delete, find_candidates
from .git import Git, GitError

_DURATION = re.compile(r'^(\d+)\s*([dwmy]?)$', re.IGNORECASE)
_DURATION_DAYS = {'d': 1, 'w': 7, 'm': 30, 'y': 365}


def parse_duration(value: str) -> timedelta:
    """Parse durations like '30', '30d', '2w', '6m', '1y' into a timedelta."""
    match = _DURATION.match(value.strip())
    if not match:
        raise argparse.ArgumentTypeError(
            f"invalid duration {value!r}: expected a number optionally followed by d, w, m or y"
        )
    amount, unit = match.groups()
    return timedelta(days=int(amount) * _DURATION_DAYS[(unit or 'd').lower()])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='git-tidy',
        description='Find and delete local branches that have already been merged.',
    )
    parser.add_argument('--version', action='version', version=f'git-tidy {__version__}')
    parser.add_argument(
        '--base',
        default='main',
        help='branch that work is merged into (default: main)',
    )
    parser.add_argument(
        '-C',
        '--repo',
        type=Path,
        default=None,
        help='path to the repository (default: current directory)',
    )
    parser.add_argument(
        '--older-than',
        type=parse_duration,
        default=None,
        metavar='AGE',
        help='only consider branches untouched for this long, e.g. 30d, 2w, 6m',
    )
    parser.add_argument(
        '--exclude',
        action='append',
        default=[],
        metavar='PATTERN',
        help='glob of branch names to protect; repeatable (adds to the defaults)',
    )
    parser.add_argument(
        '--no-default-protected',
        action='store_true',
        help=f'do not protect {", ".join(DEFAULT_PROTECTED)} by default',
    )
    parser.add_argument(
        '--include-unmerged',
        action='store_true',
        help='also list stale branches that were never merged (requires --older-than)',
    )
    parser.add_argument(
        '--delete',
        action='store_true',
        help='actually delete the branches (without this nothing is removed)',
    )
    parser.add_argument(
        '-y',
        '--yes',
        action='store_true',
        help='skip the confirmation prompt when deleting',
    )
    return parser


def format_candidate(candidate: Candidate, now: datetime) -> str:
    days = candidate.branch.age(now).days
    reasons = ', '.join(str(reason) for reason in candidate.reasons)
    return f'  {candidate.name}  ({reasons}; last commit {days}d ago)'


def confirm(count: int, stream: TextIO) -> bool:
    stream.write(f'Delete {count} branch(es)? [y/N] ')
    stream.flush()
    try:
        answer = input()
    except EOFError:
        return False
    return answer.strip().lower() in ('y', 'yes')


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.include_unmerged and args.older_than is None:
        parser.error('--include-unmerged requires --older-than')

    protected: List[str] = list(args.exclude)
    if not args.no_default_protected:
        protected.extend(DEFAULT_PROTECTED)

    git = Git(args.repo)
    now = datetime.now(timezone.utc)

    try:
        git.require_repository()
        candidates = find_candidates(
            git,
            base=args.base,
            protected=protected,
            older_than=args.older_than,
            include_unmerged=args.include_unmerged,
            now=now,
        )
    except GitError as exc:
        print(f'git-tidy: {exc}', file=sys.stderr)
        return 2

    if not candidates:
        print('Nothing to tidy.')
        return 0

    print(f'{len(candidates)} branch(es) can be removed:')
    for candidate in candidates:
        print(format_candidate(candidate, now))

    if not args.delete:
        print('\nDry run: pass --delete to remove them.')
        return 0

    if not args.yes and not confirm(len(candidates), sys.stdout):
        print('Aborted.')
        return 1

    failures = 0
    for candidate in candidates:
        try:
            delete(git, candidate)
        except GitError as exc:
            failures += 1
            print(f'git-tidy: could not delete {candidate.name}: {exc}', file=sys.stderr)
        else:
            print(f'Deleted {candidate.name}')

    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
