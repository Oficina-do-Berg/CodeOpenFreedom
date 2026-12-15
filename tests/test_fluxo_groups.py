# -*- coding: utf-8 -*-
"""pytest wrapper around the safe flow checks in ``test_fluxo.py``.

The legacy script already groups its assertions into small functions that
return ``True``/``False`` and never rotate WARP, open the TUI or touch the
credentials. Here each group becomes an individual pytest case so a single
regression shows up by name instead of hiding inside one big report.

Standalone usage is unchanged: ``python test_fluxo.py``.
"""

import pytest

import test_fluxo as legacy

GROUPS = [
    "test_classificacao",
    "test_monitor_so_linhas_novas",
    "test_auth_e_ambiente",
    "test_pid_ignora_servico",
    "test_ip_key",
    "test_anti_loop",
    "test_comandos",
    "test_limite_seguido_de_info",
    "test_timeout_por_inatividade",
    "test_tui_model_state",
]


@pytest.mark.parametrize("name", GROUPS)
def test_fluxo_group(name):
    group = getattr(legacy, name)
    assert group() is True, f"grupo '{name}' falhou (veja o stdout capturado)"
