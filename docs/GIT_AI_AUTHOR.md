# Git AI author identity

Home Manager publishes `git-ai-wrapper` and `git-set-ai-author` under `~/.local/bin`. The repository scripts manage per-repository author state under `.git/ai-author/`; they do not own global credentials.

```bash
git-set-ai-author <identity>
scripts/git-set-ai-enable.sh
```

The enable script points Cursor's `git.path` at the published wrapper. If the wrapper is absent, build and human-activate the selected Home Manager profile. The disable script removes the editor override; a later Home Manager activation restores published binaries if needed.

Never place author state in tracked files.

Human identity comes from Git's effective `user.name` and `user.email`, including
`~/.gitconfig.local`, conditional includes, repository config and command-line
`-c` overrides. The managed config contains no personal identity and enables
`user.useConfigOnly`; the wrapper rejects missing or blank identity, even when
an AI author or explicit `--author` is supplied. Native authentication remains
owned by Git and locally selected credential helpers. The public template does
not enable plaintext credential storage. Prefer native SSH or a secure credential
helper configured outside Git; do not copy credentials into this checkout.

The AI state selects the author; the configured human remains the committer.
A duplicate human `--author` from Cursor is stripped so AI state can apply;
other explicit authors win. Invalid or absent AI state uses the configured human.

Before the separately authorized local cutover, keep the existing private
`~/.gitconfig.local` and its includes in place. If it already defines both
identity keys, no provisioning is needed. If identity currently exists only in
the old managed config, the human must first put their intended `user.name` and
`user.email` in that local override using a local editor. Do not copy the whole
managed config, auth stores or credentials into the public checkout. Preserve
repository overrides and conditional includes. Check presence without printing
values, from the intended repository:

```bash
git config --get user.name >/dev/null && git config --get user.email >/dev/null
```

Review locally that both values are nonblank and correct before activation.
No live config, auth or Home Manager activation is changed by repository tests.
