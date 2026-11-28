# Cambiar el token de GitHub para MCP

1. Edita el archivo cifrado:

   ```bash
   sops ~/.config/workstation/secrets.sops.yaml
   ```

2. Actualiza `mcp.github_personal_access_token` y guarda. Nunca imprimas el valor descifrado.
3. Ejecuta `make secrets-check-ci` y `make ai-mcp-governance`.
4. Construye el perfil seleccionado y deja la activación de Home Manager como paso humano.
5. Reinicia el cliente MCP después de activar.

El login de `gh` es independiente y sigue perteneciendo a su almacén mutable local.
Para cambiar el usuario del CLI usa `gh auth switch`; no reutilices el token MCP como `GH_TOKEN` global.
