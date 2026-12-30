#!/usr/bin/env bash
# CodeOpenFreedom - instalador para Linux
set -u
cd "$(dirname "$0")"

echo "==================================================="
echo " CodeOpenFreedom - Instalacao (Linux)"
echo "==================================================="
echo

if ! command -v python3 >/dev/null 2>&1; then
    echo "[ERRO] Python 3 nao encontrado. Instale o python3 (3.8+)."
    exit 1
fi
python3 --version

PYTHON=python3
if [ ! -x "venv/bin/python" ]; then
    echo "Criando ambiente virtual isolado (venv)..."
    if python3 -m venv --system-site-packages venv >/dev/null 2>&1; then
        echo "OK - venv criado"
    else
        echo "[AVISO] Nao foi possivel criar o venv; usando o Python do sistema."
    fi
fi
if [ -x "venv/bin/python" ]; then
    PYTHON=venv/bin/python
fi

echo "Instalando dependencias (psutil, requests)..."
if ! "$PYTHON" -m pip install -q -r requirements.txt 2>/dev/null; then
    if ! "$PYTHON" -c "import psutil, requests" >/dev/null 2>&1; then
        echo "[AVISO] pip falhou; tentando --user / --break-system-packages..."
        "$PYTHON" -m pip install -q --user -r requirements.txt 2>/dev/null || \
            "$PYTHON" -m pip install -q --break-system-packages -r requirements.txt 2>/dev/null || true
    fi
fi

if "$PYTHON" -c "import psutil, requests" >/dev/null 2>&1; then
    echo "OK - Dependencias prontas"
else
    echo "[ERRO] Dependencias ausentes: psutil, requests"
    echo "       Instale manualmente: python3 -m pip install psutil requests"
    exit 1
fi

echo
echo "Verificando componentes..."
if command -v warp-cli >/dev/null 2>&1; then
    echo "OK   - warp-cli encontrado: $(command -v warp-cli) (rotacao de IP disponivel)"
else
    echo "INFO - warp-cli nao encontrado (opcional)."
    echo "       Sem WARP o CodeOpen usa conexao direta + fallback de modelos livres."
fi
if command -v opencode >/dev/null 2>&1; then
    echo "OK   - opencode encontrado: $(command -v opencode)"
else
    echo "[AVISO] opencode nao encontrado no PATH."
fi
if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    echo "OK   - ambiente grafico detectado (o TUI abre em nova janela de terminal)"
elif [ -n "${TMUX:-}" ]; then
    echo "OK   - tmux detectado (o TUI abre em nova janela do tmux)"
else
    echo "[AVISO] Sem DISPLAY/WAYLAND/tmux: instale gnome-terminal, xterm, etc."
fi

echo
echo "Instalacao concluida! Rode: ./INICIAR.sh"
