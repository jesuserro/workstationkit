# Mantenimiento manual del equipo — an earlier internal review

La semántica de fiabilidad M1–M7, la reconciliación WinGet, la evaluación de
reinicio y la configuración mínima de GitHub App están en
[MAINTENANCE_RELIABILITY.md](MAINTENANCE_RELIABILITY.md). Las rutas históricas
`dotfiles` se conservan deliberadamente para compatibilidad de estado.

El mantenimiento es manual por defecto. El usuario puede habilitar una tarea
nativa de Windows al iniciar sesión.

## Comandos

Desde WSL, dentro de la carpeta WorkstationKit:

    cd "$WORKSTATIONKIT_ROOT"
    make maintenance-preflight # compara CLI activa con declaración aprobada (offline)
    make maintenance-dry-run  # previsualiza; no modifica el equipo
    make maintenance-status   # último intento y resultados
    make maintenance-report   # disposition + último informe saneado (solo lectura)
    make maintenance-run      # sincroniza APT, Git main aprobado de Nix y WinGet/WSL
    make tooling-open         # abre el último tooling.md existente (HTML local) en Chrome

El único informe de versiones es `tooling.md`, generado por ejecución con
observaciones reales **antes de iniciar APT y después de terminar todas las fases**,
incluidas Windows/WinGet y WSL. La tabla identifica ámbito, propietario,
versiones anterior y posterior, versiones disponibles y cambios verificados;
las versiones no observadas se indican expresamente, nunca se inventan.

Al terminar se muestra en Windows Terminal un **enlace OSC 8 clicable**
(Ctrl+clic) al `tooling.html` local, generado exclusivamente desde el Markdown.
No se abre Chrome automáticamente. La alternativa es `make tooling-open`,
que presenta el último informe existente sin volver a consultar CLIs, lanzar
MCP ni actualizar nada. No hay dashboard remoto ni segunda fuente de datos.
`MAINTENANCE_FULL_OUTPUT=1 make maintenance-run` recupera la salida extensa
en terminal; por defecto los detalles están en los logs de cada fase.

Los comandos de versiones, diferencias y actualizaciones disponibles siguen
siendo de solo lectura. `maintenance-status` y `maintenance-dry-run` no mutan.

## Tarea opcional al iniciar sesión en Windows

Desde la cuenta de Windows que utiliza WSL, guarda este ejemplo como
`Maintenance-Logon.vbs` en una carpeta local de esa cuenta. Sustituye la
distribución, el usuario Linux y la ruta WSL por los de tu instalación estable
de WorkstationKit. Usa los mismos requisitos que para una ejecución manual.

```vbscript
Option Explicit
Dim shell, command
Set shell = CreateObject("WScript.Shell")
command = "wsl.exe --distribution ExampleDistro --user example --cd ""/home/example/workstationkit"" --exec zsh -lc ""exec make maintenance-run"""
WScript.Quit shell.Run(command, 0, True)
```

En el Programador de tareas de Windows, crea una tarea para tu cuenta:

- **General** — ejecutar solo cuando el usuario haya iniciado sesión y con
  privilegios limitados (deja desmarcada la opción de privilegios más altos).
- **Desencadenador** — en cada inicio de sesión de ese usuario en Windows,
  con un retraso de 3 minutos. Puede ejecutarse varias veces el mismo día.
- **Acción** — iniciar `%SystemRoot%\System32\wscript.exe` con los argumentos
  `//B //Nologo "C:\Path\To\Maintenance-Logon.vbs"`. Sustituye la ruta por la
  del archivo local.
- **Condiciones** — permitir el inicio con batería y continuar si el equipo
  pasa a batería.
- **Configuración** — si la tarea ya se está ejecutando, no iniciar otra
  instancia (`IgnoreNew`). Desmarca la detención automática por duración para
  dejar el límite de ejecución en `PT0S` (sin límite).

La tarea se registra únicamente al guardarla en el Programador. El lanzador
ejecuta WSL sin consola visible, espera a que termine y devuelve su código de
salida al Programador. Requiere Windows Script Host y el motor VBScript, que
está en desuso y puede ser una característica opcional. Si el motor no está
disponible o la política lo deshabilita, ejecuta `make maintenance-run`
manualmente desde WSL.
[Documentación de Windows Script Host](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/wscript).

Después de iniciar sesión, comprueba el resultado de la última ejecución en
el Programador y consulta `make maintenance-report` o `make tooling-open`
desde WSL. La tarea usa los mismos bloqueos, logs e informes que el comando
manual. Para volver al modo manual, deshabilita o elimina la tarea.

## Fases del mantenimiento

La terminal muestra fases, estados, heartbeats y avisos relevantes de forma
compacta, mientras que los logs conservan toda la salida stdout/stderr. `PHASED`
significa una actualización de Ubuntu aplazada por distribución gradual, no
un fallo. `HELD` indica retención intencional, como el cambio conocido MSI→MSIX
de PowerShell. Los errores reales conservan `FAIL`. En terminales incompatibles
con OSC 8 se imprime una URL `file://` absoluta y puede usarse `make tooling-open`.
`NO_COLOR` y `TERM=dumb` suprimen escapes decorativos.

1. Inventario inicial (solo lectura): identifica las versiones instaladas de
   Windows y WSL, sin arrancar servidores MCP; guarda el baseline para una
   comparación del mantenimiento completo. Si una consulta falla, queda
   `not observed` y no se considera una actualización.
2. APT: Windows llama al usuario root de la distribución Ubuntu a través de
   wsl.exe; ejecuta apt-get update y upgrade, conserva configuraciones,
   no hace dist-upgrade, autoremove o reinicio. Compara snapshots de `dpkg-query`
   antes y después, y separa paquetes actualizados, retenidos y omitidos. Solo
   publica `anterior -> posterior` cuando ambas versiones se verifican. La
   actualización de índices usa `APT::Update::Error-Mode=any` y un límite de
   180 segundos: si cualquier repositorio falla o se agota el tiempo, APT
   comunica `FAIL` y **no ejecuta** `upgrade` sobre índices antiguos.
   Ante fallos DNS en WSL, verificar primero la red y la generación automática
   de `/etc/resolv.conf` (evitar servidores DNS públicos fijados a mano).
3. Nix/Home Manager: realiza un clon aislado de `origin/main` para no cambiar
   tu rama ni tus archivos no confirmados. No actualiza inputs ni crea un lock
   efímero: verifica las revisiones exactas de `nixpkgs`, `home-manager` y
   `nixpkgs-unstable` ya aprobadas en Git, comprueba la flake y construye ambos
   perfiles. Solo entonces activa el perfil doméstico construido desde ese
   mismo lock. Bloquea una bajada de `ty` respecto al ejecutable activo. Antes
   de activar guarda las rutas de las
   generaciones anterior y candidata en `generations.tsv`; ante un fallo intenta
   restaurar la generación anterior si su activador está disponible y conserva
   el código de error original. Si falla esa recuperación, requiere intervención manual.
   Registra por separado
   lock/revisión aprobada, `flake check`, builds de casa/oficina, activación y el
   diff de herramientas relevantes frente a la generación anterior. Un fallo de
   lectura se muestra como `unknown/not verified`, nunca como una versión inventada.
4. Windows: reutiliza el plan, inventario, logs y TSV de la implementación
   WinGet con aceptación de acuerdos y modo no interactivo. Muestra cada app con
   su posición y resultado; las versiones posteriores proceden de la verificación
   ya registrada en `windows-winget-results.tsv`. No hay
   elevación implícita ni evasión de hashes o de UAC; los fallos se registran.
5. WSL: fase independiente que compara `wsl --version` antes/después y distingue
   sin cambios, actualización, reinicio pendiente o versión no verificable. Nunca
   reinicia ni ejecuta `wsl --shutdown` automáticamente.
6. FirstMate: fase informativa bajo política **PIN-FROZEN**. Comunica `FROZEN`
   con el SHA fijado; no hace `ls-remote`, no refresca ni promueve el pin, y no
   sustituye un supervisor activo. `WARN` solo si falta el checkout WorkstationKit o
   un SHA válido (fallo real, no drift de upstream). Herdr, Treehouse y el PKC
   no esencial quedan igualmente congelados: sin promoción de pins ni desactivar
   agentes, MCP, herramientas o procesos activos (incluidos Serena/GitNexus en
   uso).
   La CI de actualizaciones rutinarias Nix excluye `herdr-nix`; la propuesta
   Treehouse queda únicamente bajo `workflow_dispatch`, sin programación.
7. Informe de herramientas: reutiliza la evidencia WinGet y las observaciones
   posteriores, consolida un único `tooling.md` y genera su representación
   `tooling.html`. Es una fase de solo lectura, no instala ni arranca MCP.


## Registros

- Windows: %LOCALAPPDATA%\dotfiles\maintenance\manual-runs y
  %LOCALAPPDATA%\dotfiles\maintenance\latest-manual-status.json. Cada run guarda
  `maintenance-report.txt`; `latest-maintenance-report.txt` alimenta el comando
  de solo lectura `make maintenance-report`.
- WSL: ~/.local/state/dotfiles/manual-maintenance/runs, latest.tsv y
  latest-tooling.tsv. El último localiza el informe válido sin consultar el
  inventario de nuevo.

El informe copiable contiene revisión aprobada, fases, duraciones, actualizaciones
verificadas, warnings, fallos, skips y rutas de log relativas a `<run>`. Elimina
ANSI, tokens reconocibles y rutas de usuario; los logs locales detallados siguen
siendo la evidencia de auditoría. Un fallo parcial deja el informe y devuelve un
código distinto de cero; un `WARN` queda explícito sin fingir un `FAIL`.

`make maintenance-report` imprime primero `report=<disposition>` sin inventar
historial:

| Disposition | Significado |
|-------------|-------------|
| `never-run` | No hay `latest-maintenance-report.txt` ni historial usable |
| `legacy-incompatible` | Hay restos/historial o un latest sin marcadores BEGIN/END/Summary actuales; no se reimprime como informe vigente |
| `partial` | Informe con formato actual pero estado incompleto (`NOT_RUN` / JSON ilegible) |
| `current` | Informe vigente con marcadores actuales (puede incluir fases `FAIL`) |

### Cómo reconciliar los contadores

`UPDATED` del informe compacto cuenta **eventos de actualización verificados**
del gestor, deduplicados por fase, elemento y transición. No cuenta herramientas.
`tooling.md` distingue esos eventos de los **cambios de versión observados**
(una fila por ámbito/herramienta) y las **nuevas instalaciones** (ausencia `missing`
confirmada antes y versión observada después). Una sonda fallida, una herramienta
recién incluida en el inventario o la falta de baseline no prueban instalación.

Por ejemplo, 7 eventos, 9 cambios de versión y 1 instalación de `cf` son compatibles:
una activación puede cambiar varias CLI. Son medidas distintas y **no se suman**.
Las observaciones no atribuyen causalidad al gestor. El HTML se deriva del mismo
`tooling.md`; no hay otro inventario ni dashboard.

WinGet puede quedar en `FAIL` con `exit=0` del proceso hijo cuando el TSV de
paquetes registra fallos agregados; el informe lo anota explícitamente
(`aggregate package FAIL; process exit=0 is not authoritative`). Ver the previous internal review.

Si una fase falla, la ejecución debe informar del error. No se ejecuta ninguna
actualización en segundo plano por parte de este módulo. La última versión
disponible en un canal de Nix no tiene por qué coincidir con la publicada por
el fabricante; FirstMate tampoco sigue una versión SemVer confiable.

Las actualizaciones de inputs se proponen y validan en el PR automático de
martes/viernes. `make maintenance-run` consume únicamente el estado ya
fusionado. La protección de downgrade compara la versión de `ty` del perfil
aprobado con la versión activa; si hubiera una regresión, bloquea la
activación sin reemplazar la versión instalada. No presupone pins históricos.

**Independiente**: el GitHub Action de martes/viernes propone cambios de
`nixpkgs`, `home-manager` y `nixpkgs-unstable`, valida ambos perfiles y abre un
PR con aprobación/auto-merge según la política de GitHub. No actualiza tu portátil
ni corresponde a la propuesta
descartada de las 05:00.

## ChatGPT: instalador y verificación son resultados distintos

Se conserva el esquema TSV existente: `FAIL` significa fallo del instalador;
`WARN` con `exit_code=0` significa `PENDING_VERIFICATION`, no instalación fallida
ni actualización confirmada. `OK` solo se emite tras verificar la versión objetivo.
Los mensajes nuevos incluyen `verification_state`; los TSV antiguos con esos
campos siguen siendo compatibles. La selección de reintentos excluye los `WARN`
con exit 0, para que una verificación pendiente no provoque reinstalación.

Si el instalador pide reiniciar ChatGPT, ciérralo y ábrelo manualmente. Después,
desde WSL, indica la ruta del TSV del intento concreto:

    make maintenance-reverify-chatgpt WINGET_RESULTS='/mnt/c/.../windows-winget-results.tsv'

También en PowerShell:

    .\scripts\maintenance\reverify-chatgpt.ps1 -ResultsPath 'C:\...\windows-winget-results.tsv'

Este comando es **solo lectura y offline**: importa el TSV y consulta
`Get-AppxPackage` para el usuario actual. No invoca WinGet (ni refresca sus
fuentes), no reinstala, no mata/abre aplicaciones, no reinicia Windows y no escribe
logs, cachés, informes ni estado latest. Su JSON por stdout devuelve:

| Verificación / exit | Significado |
|---|---|
| `FAILED` / 1 | El intento original falló; no se transforma en éxito retrospectivo |
| `PENDING_VERIFICATION` / 2 | Versión distinta/desconocida, consulta fallida, identidad ambigua o evidencia incompatible |
| `CONFIRMED` / 0 | Instalador original exit 0 y paquete registrado sano con versión igual al objetivo |

La confirmación prueba registro y versión actuales, no que el proceso abierto ya
use esa versión, ni que se haya producido un reinicio. Si se observa una versión
posterior distinta al objetivo, queda pendiente: no se atribuye al intento anterior.
El informe histórico conserva su warning; la salida de esta consulta es una
observación posterior y no una segunda fuente persistente de verdad.

La identidad se toma del [manifiesto WinGet de OpenAI.ChatGPT](https://github.com/microsoft/winget-pkgs/blob/master/manifests/o/OpenAI/ChatGPT/26.1013.4894.0/OpenAI.ChatGPT.installer.yaml):
familia `OpenAI.Codex_2p2nqsd0c76g0`. El paquete legado
`OpenAI.ChatGPT-Desktop` no confirma este objetivo. Si upstream cambia esa
identidad, el comando falla cerrado y requiere revisar el contrato.

## Simulación determinista

Las pruebas y la aceptación visual usan `-Simulate` con fixtures versionados;
nunca llaman a APT, Nix, WinGet, WSL o FirstMate reales. Ejemplo desde WSL:

    state="$(mktemp -d)"
    powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass \
      -File "$(wslpath -w scripts/maintenance/manual-windows.ps1)" \
      -Simulate -Scenario success \
      -FixtureRoot "$(wslpath -w tests/fixtures/maintenance)" \
      -StateRoot "$(wslpath -w "$state")"

Escenarios: `success`, `no-change`, `localized-unknown` y `partial-failure`.

## Preflight local: aprobación y activación son estados distintos

`make maintenance-preflight` (también `manual-linux.sh --preflight`) consulta el
**`origin/main` local ya conocido**, muestra su SHA y el hash del `flake.lock`
comprometido. No hace fetch: puede estar atrasado frente a GitHub. Para revisar
un main más reciente, el usuario puede ejecutar deliberadamente `git fetch origin main` antes del
preflight. La fusión/aprobación en GitHub permite consumir el pin;
no demuestra que esté instalado. Nunca se usa «latest upstream» como aprobado.

El comando evalúa las declaraciones reales de `home.packages` del perfil
`jesus@home-wsl` en ese commit (incluidas las derivaciones propias de Astral,
Neon y Vercel, y `cf` cuando esté declarado). No mantiene otra tabla de versiones.
Usa Nix offline, store de solo lectura, sin evaluación de builds/IFD, sin
regeneración del lock y con caché temporal descartable. Si falta una fuente
local necesaria, no la descarga para mejorar el informe: muestra `UNKNOWN`.
Las únicas consultas a las CLI activas son `--version`; no consulta auth ni MCP.

| Plan | Significado |
|------|-------------|
| `CHANGE` | Versión activa distinta de la declaración aprobada; no implica upgrade (podría ser downgrade) |
| `NOOP` | Ambas versiones coinciden; solo para esa CLI, no para toda la generación |
| `MISSING` | CLI ausente, pero versión aprobada conocida; instalación prevista al activar |
| `UNKNOWN` | Declaración ausente/ambigua, Nix/fuentes no disponibles o fallo de sonda; no se afirma un cambio ni NOOP |

`UNKNOWN` devuelve código distinto de cero para que la falta de evidencia quede
visible. La coincidencia de versiones tampoco prueba el origen de la generación
activa ni que PATH apunte a Home Manager. `make nix-drift` sigue disponible como
comparación con nixpkgs-unstable; para las herramientas con derivaciones propias,
el preflight consulta su declaración del perfil, no el paquete homónimo de Nixpkgs.
`maintenance-status` muestra el último intento; `maintenance-report` conserva
el informe real y `tooling.html` muestra observaciones, sin convertir aprobación
en instalación. `maintenance-dry-run` solo describe las operaciones, sin sondear
ni escribir estado. Ninguno de estos comandos activa Home Manager.

El preflight es una observación, no un permiso persistente ni un bloqueo nuevo
para mantenimiento. `make maintenance-run` inicia las fases mutantes tanto en
modo manual como desde la tarea opcional. Vuelve a clonar main: si cambió desde
el preflight, su SHA registrado gobierna la ejecución. GitHub puede detectar y
aprobar automáticamente. En una terminal interactiva, el enlace local a
`tooling.html` aparece cuando el informe se genera correctamente.

Antes de evaluar ese clon limpio, la fase Nix exige el selector HOME privado
`~/.config/workstation/home-mcp-tunnel-hostname` (archivo regular del usuario,
modo 0600) y comprueba sin imprimir valores que no sea el placeholder y que
coincida con el hostname del kernel. Solo la evaluación impura de home-wsl recibe
el valor; office-wsl sigue independiente. Un fallo bloquea antes del build y de
la activación. La preparación está en el runbook de HOME MCP.

Si la activación candidata falla, la recuperación automática solo ejecuta el
activador anterior cuando su unidad HOME MCP contiene exactamente el mismo
`ConditionHost` validado. Una unidad ausente, con placeholder o con otro valor
se rechaza sin imprimir hostnames; la recuperación pasa a inspección humana.

## Recuperación manual tras fallo parcial

`make maintenance-preflight` y `make maintenance-dry-run` nunca activan ni revierten
ningún componente. Durante `make maintenance-run`, un fallo de activación
intenta restaurar la generación Home Manager anterior. No revierte APT, WinGet o WSL.
Si esa restauración falla o ha dejado cambios parciales:
conservar logs, consultar `make maintenance-status` y `make maintenance-report`,
y revisar `runs/<id>/generations.tsv`, `revisions.txt` y `maintenance.log` antes
de reintentar. El fallo sigue siendo `FAIL` aunque se genere un informe.

1. Inspeccionar `home-manager generations` y la ruta `previous_generation`
   registrada. Verificar que la generación elegida existe y corresponde al perfil
   correcto; si falta, detenerse y diagnosticar, sin adivinar una ruta.
2. Solo por decisión humana, ejecutar el activador de esa generación concreta:
   `/nix/store/<generacion-elegida>-home-manager-generation/activate`. Esto es una
   activación real; **no** ejecutar como parte del preflight o de pruebas.
   No usar borrados de generaciones ni `nix-collect-garbage`; una nueva reversión debe ser deliberada.
3. Abrir una shell nueva y verificar `command -v` y `--version` de `ruff`, `ty`,
   `uv`, `neon`, `vercel` y, cuando exista, `cf`; comprobar `home-manager generations`
   y las funciones de shell necesarias. Usar un proyecto desechable para smoke
   de lint/tipos; `--help` de las CLI cloud permite comprobar arranque sin login,
   despliegues ni cambios remotos. Revisar por separado cada fase fallida de
   APT/WinGet/WSL: volver a una generación HM no revierte esas operaciones.
4. Volver a consultar el preflight y los informes. El informe previo sigue siendo
   evidencia del intento fallido, no prueba del rollback manual. Registrar las
   comprobaciones y decidir explícitamente cuándo reintentar mantenimiento.

Estas instrucciones describen recuperación; no afirman que se haya ejecutado.

## Comprobación preventiva de almacenamiento

Ejecuta `make maintenance-health` desde WSL o pulsa **Check workstation
health** en Herdr Health. Cada lectura comprueba el espacio de la unidad del
sistema Windows, el tamaño de los archivos VHDX de Ubuntu y Docker Desktop,
el uso interno de la raíz WSL, la respuesta del socket local de Docker y
los estados del servicio y la tarea de los conectores. Un conector en
ejecución indica estado local del proceso. Usa el cliente del conector para
confirmar conectividad de extremo a extremo. Las lecturas sin evidencia
aparecen como `unavailable`. El tamaño VHDX es la longitud del archivo en
Windows. Para archivos dispersos o comprimidos, puede diferir del espacio
asignado en NTFS. Si Docker usa una ubicación personalizada, comprueba el
archivo en **Docker Desktop → Settings → Resources → Advanced**. Consulta
el disco que contiene cada VHDX si está en otra unidad.

El aviso de espacio libre se activa por debajo del 10 % en la unidad del
sistema Windows o en la raíz WSL. Para una revisión puntual usa `btop` para
CPU/RAM en WSL y `dua /ruta/acotada` para un árbol concreto. Para investigar el
uso interno de Docker, si tienes acceso al socket local, ejecuta
`docker --host unix:///var/run/docker.sock system df` desde una sesión sin
`DOCKER_CONTEXT`. La revisión de Docker puede tardar. El informe de Health
conserva la fecha de captura y marca la lectura como desactualizada a los dos
minutos. Las comprobaciones se ejecutan a petición, sin elevación.

### Intervención manual en VHDX

1. Confirma la ventana de mantenimiento con el operador. Comprueba los paneles
   Local CI y Agents y el estado de DevXKit en los worktrees afectados. Si hay
   CI, agentes, compilaciones o trabajo activo, pospón la intervención. Antes
   de parar WSL, verifica acceso por consola Windows o mediante el
   [conector nativo Windows independiente](runbooks/home-mcp-tunnel-windows.md).
2. Identifica el VHDX exacto, su unidad y espacio disponible. Guarda en otra
   unidad una exportación recuperable de Ubuntu y una copia de los datos de
   Docker, incluidos volúmenes o datos montados desde el host según corresponda.
   Cierra Docker Desktop por completo antes de copiar su VHDX. Verifica los
   archivos de respaldo y el procedimiento de restauración.
   [Exportación WSL](https://learn.microsoft.com/en-us/windows/wsl/basic-commands#export-a-distribution)
   · [Respaldo de Docker Desktop](https://docs.docker.com/desktop/settings-and-maintenance/backup-and-restore/)
3. Para intervenir sobre un VHDX de WSL, cierra las sesiones y herramientas
   que puedan reiniciarlo. Desde Windows, el operador ejecuta
   `wsl --shutdown` cuando el procedimiento requiera parada completa y
   comprueba con `wsl --list --running` que ninguna distribución sigue activa.
   Confirma también que Docker sigue cerrado y el disco está desmontado antes
   de seguir el procedimiento del proveedor. Reserva la elevación, si se
   requiere, para la acción manual autorizada.
   [Espacio en discos WSL](https://learn.microsoft.com/en-us/windows/wsl/vhd-size)
   · [Condiciones de compactación en Windows](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/compact-vdisk)
4. Arranca Ubuntu y Docker Desktop, verifica los proyectos, contenedores y
   datos esperados, confirma los conectores desde sus clientes y vuelve a
   ejecutar `make maintenance-health`. Conserva los respaldos hasta validar
   la recuperación. Cualquier compactación, borrado de volúmenes o GC de Nix
   requiere una decisión separada del operador.
