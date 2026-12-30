# -*- coding: utf-8 -*-
"""
Testes do porte Linux (sem tocar em WARP, OpenCode ou chats reais).
"""

import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core.opencode as ocmod
from core import OpenCodeManager, ConnectionManager
from core.orchestrator import Orchestrator
from test_orquestrador import (
    FakeConfig, FakeConnection, FakeRotator, FakeOpenCode, FakeMonitor,
)


def check(name, condition, detail=""):
    status = "OK " if condition else "FAIL"
    print(f"  [{status}] {name}" + (f" - {detail}" if detail and not condition else ""))
    return bool(condition)


def test_terminal_argv():
    print("\n1. Emulador de terminal (Linux)")
    om = OpenCodeManager(FakeConfig())
    cmd = ["/home/u/.opencode/bin/opencode", "--standalone"]

    env = {"DISPLAY": ":0", "WAYLAND_DISPLAY": "", "TERMINAL": ""}
    with patch.dict(os.environ, env, clear=False), \
         patch("core.opencode.shutil.which",
               side_effect=lambda n: "/usr/bin/gnome-terminal" if n == "gnome-terminal" else None):
        argv = om._linux_terminal_argv(cmd)
    ok = check("usa gnome-terminal -- <cmd>",
               argv == ["/usr/bin/gnome-terminal", "--", *cmd], str(argv))

    env = {"DISPLAY": ":0", "WAYLAND_DISPLAY": "", "TERMINAL": "xterm"}
    with patch.dict(os.environ, env, clear=False), \
         patch("core.opencode.shutil.which", return_value=None):
        argv = om._linux_terminal_argv(cmd)
    ok &= check("respeita $TERMINAL", argv == ["xterm", "-T", "OpenCode", "-e", *cmd], str(argv))

    env = {"DISPLAY": "", "WAYLAND_DISPLAY": "", "TMUX": "/tmp/tmux-1000/default,1,0"}
    with patch.dict(os.environ, env, clear=False), \
         patch("core.opencode.shutil.which",
               side_effect=lambda n: "/usr/bin/tmux" if n == "tmux" else None):
        argv = om._linux_terminal_argv(cmd)
    ok &= check("dentro do tmux usa tmux new-window",
                bool(argv) and argv[:2] == ["tmux", "new-window"], str(argv))
    return ok


def test_start_linux():
    print("\n2. start() no Linux abre o TUI pelo emulador e descobre o PID")
    om = OpenCodeManager(FakeConfig())
    om.opencode_path = "/home/u/.opencode/bin/opencode"
    om.working_dir = "/tmp/proj"
    om.is_running = lambda *a, **k: False
    om.supports_standalone = lambda: True

    class FakeProc:
        pid = 999
        returncode = None

        def poll(self):
            return None

    class FakePsutil:
        @staticmethod
        def Process(pid):
            class P:
                def create_time(self):
                    return 1.0
            return P()

    argv = ["/usr/bin/gnome-terminal", "--", om.opencode_path, "--standalone", "--session", "ses_x"]
    with patch.object(ocmod, "IS_WINDOWS", False), \
         patch.object(ocmod, "psutil", FakePsutil), \
         patch.object(ocmod.subprocess, "Popen", return_value=FakeProc()) as popen, \
         patch.object(om, "_linux_terminal_argv", return_value=argv) as term, \
         patch.object(om, "_find_tui_pid", return_value=4242):
        ok = om.start(folder="/tmp/proj", session_id="ses_x")

    ok = check("start retornou True", ok)
    ok &= check("abriu via emulador de terminal", term.called and popen.call_args[0][0] == argv,
                str(popen.call_args))
    ok &= check("PID do TUI descoberto", om.pid == 4242, str(om.pid))
    return ok


def _build_direct(probe_results=None, resume_results=None, free=None, **cfg):
    config = FakeConfig(**cfg)
    conn = FakeConnection()
    conn.current_method = "Direct"
    conn.proxy_url = None
    rot = FakeRotator(conn)
    oc = FakeOpenCode(probe_results, resume_results)
    oc.list_free_models = lambda: list(free or [])
    mon = FakeMonitor()
    return Orchestrator(conn, oc, rot, mon, config), oc, rot, mon, conn


def test_direct_fallback():
    print("\n3. Modo Direct: sem WARP, fallback de modelos livres")
    orch, oc, rot, mon, conn = _build_direct(
        probe_results=[("burned", "limit"), ("burned", "limit"), ("ok", "")],
        resume_results=[("ok", "")],
        free=["opencode/free-a", "opencode/free-b"],
        model_candidates=[], last_good_model="",
    )
    with patch("core.orchestrator.time.sleep", return_value=None):
        orch.handle_limit_detected()
    ok = check("não tentou rotacionar IP", rot.rotation_count == 0, str(rot.rotation_count))
    ok &= check("testou atual, free-a, free-b",
                oc.probe_models == ["opencode/model-a", "opencode/free-a", "opencode/free-b"],
                str(oc.probe_models))
    ok &= check("retomou com free-b",
                oc.resume_calls_detail == [("opencode/free-b", "ses_test")],
                str(oc.resume_calls_detail))
    ok &= check("fixou o modelo na sessão e no TUI",
                oc.models_fixed == [("ses_test", "opencode/free-b")]
                and oc.models_fixed_tui == ["opencode/free-b"])
    ok &= check("reabriu o TUI na mesma sessão",
                oc.started_with == [(None, True, "ses_test")], str(oc.started_with))

    print("\n4. Modo Direct: rota atual voltou a aceitar o modelo -> retoma sem fallback")
    orch, oc, rot, mon, conn = _build_direct(
        probe_results=[("ok", "")], resume_results=[("ok", "")])
    with patch("core.orchestrator.time.sleep", return_value=None):
        orch.handle_limit_detected()
    ok &= check("não rotacionou", rot.rotation_count == 0, str(rot.rotation_count))
    ok &= check("retomou o mesmo modelo",
                oc.resume_calls_detail == [("opencode/model-a", "ses_test")],
                str(oc.resume_calls_detail))
    ok &= check("sem fallback", orch.model_switch_count == 0, str(orch.model_switch_count))
    return ok


def test_connect_fallback():
    print("\n5. connect(AUTO) sem WARP cai para Direct")
    cfg = FakeConfig(connection_method="AUTO", allow_direct_fallback=True)
    cm = ConnectionManager(cfg)
    with patch.object(cm, "check_warp_installed", return_value=False), \
         patch.object(cm, "get_current_ip", return_value="1.2.3.4"):
        ok, msg = cm.connect("AUTO")
    ok2 = check("AUTO -> Direct", ok and cm.current_method == "Direct",
                f"{ok} {msg} {cm.current_method}")

    cfg.values["allow_direct_fallback"] = False
    cm2 = ConnectionManager(cfg)
    with patch.object(cm2, "check_warp_installed", return_value=False):
        ok, msg = cm2.connect("WARP")
    ok2 &= check("WARP explícito sem fallback retorna erro", not ok, f"{ok} {msg}")
    return ok2


def main():
    tests = [
        test_terminal_argv,
        test_start_linux,
        test_direct_fallback,
        test_connect_fallback,
    ]
    results = []
    for test in tests:
        try:
            results.append(bool(test()))
        except Exception as e:
            import traceback
            print(f"  [FAIL] {test.__name__}: {e}")
            traceback.print_exc()
            results.append(False)

    print("\n" + "=" * 70)
    passed = sum(1 for r in results if r)
    print(f" RESULTADO: {passed}/{len(results)} grupos passaram")
    print("=" * 70)
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
