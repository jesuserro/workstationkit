# Git diffstat

`git diffstat` shows the file-level statistics for changes on the current branch.
It compares against `main` unless an explicit base is passed.

```bash
git diffstat
git diffstat release/next
git diffstat feature/parent
```

The helper validates that it runs inside a Git repository and that the selected
base exists, then executes the equivalent of:

```bash
git diff --stat main..HEAD
```

Use `git diffstat --help` for the compact command reference.
