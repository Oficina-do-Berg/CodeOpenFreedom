# -*- coding: utf-8 -*-
"""pytest wrapper around the orchestrator checks in ``test_orquestrador.py``.

The legacy script builds the orchestrator with fake connection, rotator,
OpenCode and monitor objects, so nothing real is started. Each group runs as
its own pytest case for a precise failure name.

Standalone usage is unchanged: ``python test_orquestrador.py``.
"""

import pytest

import test_orquestrador as legacy

GROUPS = [
    "test_normal",
    "test_rota_queimada",
    "test_resume_limitado",
    "test_sem_sessao",
    "test_cacada_esgotada",
    "test_fallback_modelo",
    "test_probe_quebrado",
    "test_anti_loop",
    "test_retomada_aviso_nao_descarta_rota",
    "test_concorrencia_bloqueia_start",
    "test_nova_conversa",
]


@pytest.mark.parametrize("name", GROUPS)
def test_orchestrator_group(name):
    group = getattr(legacy, name)
    assert group() is True, f"grupo '{name}' falhou (veja o stdout capturado)"
