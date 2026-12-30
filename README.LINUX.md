# CodeOpenFreedom no Linux

Porte do CodeOpenFreedom original (Windows) para Linux. A lógica de desbloqueio
é a mesma; o que mudou foi a camada de terminal, os caminhos e o início do TUI.

## Requisitos

- Python 3.8+ com `psutil` e `requests` (o `INSTALAR.sh` cuida disso)
- OpenCode CLI no `PATH` (testado com `opencode v2.6.7`; `--standalone`,
  `service`, `run --format json`, `--archived`, `-s`, `-m` são detectados
  automaticamente)
- Um emulador de terminal para o TUI abrir em outra janela:
  `gnome-terminal`, `konsole`, `xfce4-terminal`, `xterm`, `kitty`, `alacritty`,
  `wezterm`, `foot`, `ptyxis`, `kgx`, `tilix` ou `x-terminal-emulator`.
  Dentro do `tmux` ele abre uma nova janela do tmux.
- **Opcional:** Cloudflare WARP (`warp-cli`) para rotação de IP.

## Instalar e rodar

```bash
cd CodeOpenFreedom
./INSTALAR.sh
./INICIAR.sh
```

`INICIAR.sh` mantém o diretório atual, então rode-o de dentro do projeto em que
quer abrir o OpenCode (ou passe o caminho depois em Configurações do OpenCode).
O OpenCode TUI abre em uma nova janela de terminal; o menu do CodeOpen continua
no terminal onde você o iniciou.

## Sem WARP (padrão no Linux sem `warp-cli`)

O `connection_method` padrão agora é `AUTO`:

- WARP instalado → conecta via proxy local `127.0.0.1:40000` e rotaciona o IP
  como no original.
- WARP ausente → conexão direta (`Direct`). Quando o limite aparece, o
  CodeOpen pula a caça de IP, valida a rota atual, e usa o **fallback de modelos
  livres** (`opencode/*-free` etc.): testa com `pong`, fixa o modelo novo na
  sessão e no `model.json` do TUI e reabre a conversa com `--session <id>`.

Para forçar WARP sem fallback, edite
`~/.opencode-infinity-simple/config.json`:

```json
{ "connection_method": "WARP", "allow_direct_fallback": false }
```

## Diferenças do porte

- `utils/terminal.py`: leitura de teclas multiplataforma (`msvcrt` no Windows,
  `termios` + `select` no POSIX), setas/Enter/ESC/W/S, sem eco.
- `select_language.py` e `cli.py`: usam a nova camada; `clear`/ANSI no POSIX.
- `core/opencode.py`: localiza o binário em `~/.opencode/bin/opencode`,
  `~/.local/bin`, `/usr/local/bin`, `/usr/bin`; respeita `XDG_CONFIG_HOME`,
  `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `XDG_STATE_HOME`; backup/arquivo usam
  caminhos XDG em vez de `%LOCALAPPDATA%`; o TUI é aberto em nova janela de
  terminal; `find_service_pid` funciona com o processo `opencode serve --service`.
- `core/connection.py`: `AUTO`/`WARP`/`DIRECT`, detecção de `warp-cli` no Linux,
  fallback para conexão direta quando WARP não existe.
- `core/orchestrator.py`: em modo `Direct` (sem WARP) não tenta rotacionar IP;
  valida a rota atual e vai direto para o fallback de modelos livres.
- `core/rotator.py`: rotação/limpeza em modo não-WARP retorna erro claro; o Deep
  Reset ainda arquiva chats e limpa cache mesmo sem WARP.
- `INICIAR.sh` / `INSTALAR.sh`: equivalentes Linux dos `.bat` (os `.bat`
  continuam no repositório para o Windows).

## Observações de segurança / limites

- O Deep Reset arquiva `opencode.db*` e `storage/` em `Desktop/opencode_chats_archiviate`
  (ou `~/opencode_chats_archiviate` se não houver Desktop) e apaga os originais.
  Ele também tenta remover `~/.local/share/opencode/auth.json`; no OpenCode v2
  algumas credenciais ficam no próprio banco, então o backup do banco é o que
  preserva o login.
- `ROTACIONAR IP` exige `warp-cli`; sem ele o menu informa que a rotação não
  está disponível.
- O limite gratuito do OpenCode é por **modelo**; por isso o fallback de modelos
  livres costuma ser o que realmente desbloqueia, com ou sem WARP.
