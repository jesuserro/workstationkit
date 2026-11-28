# Git clean branches

`git clean-branches` removes merged `codex/` and `archive/` branches after
switching to `main` and fetching remote state. It keeps `main` and `master`.

```bash
git clean-branches
```

The script checks that it runs inside a Git repository, verifies that `main`
exists, checks it out, runs `git fetch --prune`, and considers only branches
already merged into `main`. It removes matching local branches with
`git branch -d` and matching remote branches with `git push origin --delete`.

This command deletes branches locally and remotely. Inspect the candidate branch
sets before running it when the repository contains shared work:

```bash
git branch --merged main --format='%(refname:short)' | grep -E '^(codex|archive)/'
git branch -r --merged main --format='%(refname:short)' | grep -E '^origin/(codex|archive)/'
```

Configuration lives at the top of `scripts/git_clean_branches.sh`:

```bash
BASE_BRANCH="main"
CODEX_PREFIX="codex/"
ARCHIVE_PREFIX="archive/"
BRANCHES_TO_KEEP=("main" "master")
```
