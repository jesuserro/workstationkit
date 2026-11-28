# Autenticación de GitHub CLI

Home Manager configura el comportamiento no secreto de `gh`, pero no administra `~/.config/gh/hosts.yml`.

```bash
gh auth status
github-identity-check --offline --warn-only
```

Realiza `gh auth login` o la rotación de credenciales como acción humana. No copies el almacén de autenticación al repositorio ni a sops-nix. El token MCP cifrado es una credencial distinta.

Cambia la identidad interactiva con `gh auth switch --user jesuserro` o `gh auth switch --user <office-user>`. No exportes `GH_TOKEN` ni `GITHUB_TOKEN` globalmente para el CLI: esas variables anulan el almacén de `gh`.

El MCP de GitHub usa únicamente `GITHUB_PERSONAL_ACCESS_TOKEN`, cargado por su launcher desde el fichero privado de sops-nix.

Codex puede conservar variables antiguas en `~/.codex/shell_snapshots`. Tras una rotación, ejecuta primero el diagnóstico read-only `scripts/diagnose-secret-surfaces.sh`; si confirma snapshots obsoletos, ciérralo y limpia con `rm -f ~/.codex/shell_snapshots/*` antes de reiniciar.

## Perfil de oficina (override local)

Los forks de oficina no están codificados en el repositorio. En la máquina de oficina,
declara su origen en el fichero local `~/.config/workstationkit/github-identity.env` (legado: `~/.config/dotfiles/github-identity.env`)
(no versionado):

```bash
DOTFILES_GITHUB_OFFICE_ORIGINS="<office-user>/dotfiles"   # lista separada por espacios o comas
```

Sin esa línea, `github-identity-check` informa de un perfil `unknown` (solo aviso).
