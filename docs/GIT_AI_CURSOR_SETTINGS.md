# Cursor Git wrapper settings

`scripts/git-set-ai-enable.sh` edits the resolved Cursor User `settings.json` and sets `git.path` to `~/.local/bin/git-ai-wrapper`. That binary is published by Home Manager.

The script backs up settings, migrates the legacy alternate settings location when safe, and never writes repository credentials. Reload Cursor after changing the setting.

See [GIT_AI_AUTHOR.md](GIT_AI_AUTHOR.md) for the author-state contract.
