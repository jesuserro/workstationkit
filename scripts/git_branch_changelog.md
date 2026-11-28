# Git branch changelog

`git branch-changelog` generates a Markdown changelog for the current branch.
It compares against `main` unless an explicit base is provided.

```bash
git branch-changelog
git branch-changelog --base release/next
git branch-changelog -b feature/parent
```

The output is written to `releases/branch_<current-branch>.md`. Commits are
grouped by common Conventional Commit terms when possible. The generated file
records the current branch, selected base, commit count, and generation time.

Run it from a feature branch. Running it from the selected base exits without
generating a changelog.

```text
Default base: main
Override: --base <branch> or -b <branch>
```
