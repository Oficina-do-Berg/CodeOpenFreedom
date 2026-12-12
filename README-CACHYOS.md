# CodeOpenFreedom en CachyOS

## Requisitos

- Python 3 y `venv` (`sudo pacman -S python`).
- OpenCode instalado y disponible como `opencode` en `PATH`.
- Cloudflare WARP con `warp-cli` instalado, registrado y con modo proxy local disponible.
- Un emulador de terminal gráfico para abrir el TUI de OpenCode. En CachyOS KDE normalmente se usa Konsole.

## Instalar y ejecutar

Desde esta carpeta:

```bash
chmod +x INSTALAR.sh INICIAR.sh
./INSTALAR.sh
./INICIAR.sh
```

El instalador crea `venv/` e instala `requirements.txt`. El lanzador abre el selector de idioma y luego el menú de CodeOpenFreedom. Usa `W`/`S` o las flechas para navegar y Enter para seleccionar.

## Un solo archivo

También puedes copiar `CodeOpenFreedom-CachyOS.run` al Escritorio de CachyOS y ejecutarlo desde una terminal:

```bash
chmod +x CodeOpenFreedom-CachyOS.run
./CodeOpenFreedom-CachyOS.run
```

Ese archivo despliega la aplicación en `~/.local/share/CodeOpenFreedom-CachyOS`, crea el entorno e instala las dependencias de Python la primera vez, y crea un acceso directo en el Escritorio cuando el entorno lo permite. Sigue necesitando Python 3, WARP y OpenCode instalados en CachyOS.

### Generar el `.run`

`CodeOpenFreedom-CachyOS.run` es un artefacto: no se versiona, se arma desde esta carpeta con cualquier Python 3 (sin dependencias, también desde Windows):

```bash
python empaquetar_cachyos.py            # escribe CodeOpenFreedom-CachyOS.run al lado
python empaquetar_cachyos.py --salida /tmp/CodeOpen.run
```

El script empaqueta sólo lo necesario en tiempo de ejecución (`cli.py`, `main.py`, `select_language.py`, `core/`, `utils/`, `assets/`, los lanzadores y la documentación), con saltos de línea LF y rutas POSIX, y al final verifica que el payload se pueda releer y descomprimir antes de dar el archivo por bueno.

Para actualizar una copia ya instalada, volvé a ejecutar el `.run`: sobrescribe el código y conserva el idioma elegido.

## WARP

El programa configura WARP en modo proxy local, en el puerto `40000`, y verifica la ruta antes de abrir OpenCode. Cloudflare documenta el uso de `warp-cli` en Linux; comprueba los comandos que ofrece tu versión con `warp-cli --help` y `warp-cli mode --help`. Si el cliente no permite `mode proxy` o configurar el puerto proxy, la conexión WARP de CodeOpenFreedom no podrá arrancar.

La disponibilidad del paquete oficial de Cloudflare para CachyOS puede variar; el instalador de este proyecto no instala WARP ni modifica servicios del sistema.
