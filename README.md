# git-tidy

Find and delete the local branches you already merged and forgot about.

`git branch --merged` only knows about branches whose commits are literal ancestors of your base branch. If you use GitHub's **Squash and merge** (or rebase-merge), your local branch is not an ancestor of `main` even though its work is fully in `main` — so it never shows up, and it piles up. `git-tidy` catches those too, by comparing patch ids rather than commit SHAs.

## Install

```bash
pipx install git+https://github.com/EliteVenom2064/git-tidy.git
```

Or from a clone:

```bash
pip install -e ".[dev]"
```

No dependencies beyond the Python standard library and `git` itself. Because the executable is named `git-tidy`, git picks it up as a subcommand — `git tidy` works too.

## Usage

Nothing is ever deleted unless you pass `--delete`:

```console
$ git tidy --base main
3 branch(es) can be removed:
  fix/typo-in-readme  (squash-merged; last commit 96d ago)
  feature/old-api  (merged, stale; last commit 61d ago)
  spike/redis  (upstream-gone; last commit 12d ago)

Dry run: pass --delete to remove them.
```

```console
$ git tidy --base main --older-than 30d --delete
2 branch(es) can be removed:
  fix/typo-in-readme  (squash-merged, stale; last commit 96d ago)
  feature/old-api  (merged, stale; last commit 61d ago)
Delete 2 branch(es)? [y/N] y
Deleted fix/typo-in-readme
Deleted feature/old-api
```

## How a branch is selected

A branch is a candidate when **any** of these hold:

| Reason | Meaning | Detected with |
|---|---|---|
| `merged` | tip is an ancestor of the base branch | `git merge-base --is-ancestor` |
| `squash-merged` | every commit has an equivalent patch in base | `git cherry` |
| `upstream-gone` | the remote branch it tracked was deleted | `%(upstream:track)` |
| `stale` | no commits for `--older-than` | `%(committerdate)` |

`stale` on its own is not enough — an old branch full of unmerged work is exactly the thing you don't want deleted. Pass `--include-unmerged` if you really do want those listed.

Never touched, ever:

- the branch you have checked out
- the base branch
- `main`, `master`, `develop`, `release/*` (disable with `--no-default-protected`)
- anything matching an `--exclude` glob

## Options

```
--base BRANCH            branch that work is merged into (default: main)
-C, --repo PATH          repository to operate on (default: cwd)
--older-than AGE         only branches untouched this long: 30d, 2w, 6m, 1y
--exclude PATTERN        glob of branch names to protect (repeatable)
--no-default-protected   stop protecting main/master/develop/release/*
--include-unmerged       also list stale branches that were never merged
--delete                 actually delete (default is a dry run)
-y, --yes                skip the confirmation prompt
```

Exit codes: `0` success, `1` aborted at the prompt or a deletion failed, `2` git error (bad base branch, not a repository).

## Recovering a mistake

Deleting a branch only removes a ref; the commits stick around until garbage collection. `git-tidy` deletes with `-D` for anything that isn't a plain ancestor merge, so if you removed something you wanted:

```bash
git reflog                     # find the sha the branch pointed at
git branch feature/old-api <sha>
```

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

The tests build real throwaway repositories in `tmp_path` and run actual git commands against them — no mocks, so squash-merge detection is verified against git's real behavior.

## License

MIT
