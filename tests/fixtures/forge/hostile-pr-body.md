# Hostile-but-benign forge payload fixture (previous review)

This Markdown is documentation data. Shell must not execute it.

## Backticks

Run `make update` only when a human explicitly asks for residual OS refresh.

Inline code: `echo "should stay literal"`.

## Command substitution spellings

- Dollar-paren: `$(touch FORGE_PAYLOAD_EXECUTED)`
- Backtick form documented above must not expand either.

## Quotes and multiline

He said: "don't interpolate $HOME or `$PATH`".

```bash
# Fenced example — still payload bytes, not a shell program for the publisher
sudo apt-get update -y
echo 'single-quoted $() `make update`'
echo "double-quoted $(true)"
```

## Heredoc-sensitive lines

EOF
'EOF'
"EOF"
END
