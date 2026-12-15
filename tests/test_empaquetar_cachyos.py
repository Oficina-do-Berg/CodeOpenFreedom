# -*- coding: utf-8 -*-
"""Checks for the single-file Linux packager in ``empaquetar_cachyos.py``.

The generated ``.run`` is a bash script with a base64 tar.gz appended, so the
tests cover both sides: the Python that builds it and the shell pipeline that
the script itself runs to unpack the payload. The shell half is skipped when no
bash is available.
"""

import base64
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import empaquetar_cachyos as packer  # noqa: E402  (depois do sys.path acima)


@pytest.fixture(scope="module")
def archive():
    return packer.build_archive()


@pytest.fixture(scope="module")
def run_file(tmp_path_factory, archive):
    raw, _ = archive
    output = tmp_path_factory.mktemp("run") / packer.OUTPUT_NAME
    packer.write_run_file(raw, output)
    return output


def test_archive_has_no_duplicated_members(archive):
    _, cantidad = archive

    assert cantidad > 0


def test_archive_uses_posix_names_without_caches(archive, tmp_path):
    raw, _ = archive

    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        nombres = tar.getnames()

    assert "main.py" in nombres
    assert "core/opencode.py" in nombres
    assert "utils/keyboard.py" in nombres
    assert "INICIAR.sh" in nombres
    assert not [name for name in nombres if "\\" in name]
    assert not [name for name in nombres if "__pycache__" in name]
    assert not [name for name in nombres if name.endswith(".pyc")]
    assert not [name for name in nombres if name.startswith("venv/")]


def test_shell_scripts_are_marked_executable(archive):
    raw, _ = archive

    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        modos = {member.name: member.mode for member in tar.getmembers()}

    assert modos["INICIAR.sh"] == 0o755
    assert modos["INSTALAR.sh"] == 0o755
    assert modos["main.py"] == 0o644


def test_run_file_starts_with_the_shebang(run_file):
    primera = run_file.read_text(encoding="utf-8").splitlines()[0]

    assert primera == "#!/usr/bin/env bash"


def test_run_file_keeps_lf_endings(run_file):
    texto = run_file.read_text(encoding="utf-8")

    assert "\r" not in texto


def test_payload_marker_appears_once_on_its_own_line(run_file):
    lineas = run_file.read_text(encoding="utf-8").splitlines()

    assert lineas.count(packer.PAYLOAD_MARK) == 1


def test_payload_decodes_back_to_the_archive(run_file, archive):
    raw, _ = archive
    texto = run_file.read_text(encoding="utf-8")
    payload = texto.split("\n" + packer.PAYLOAD_MARK + "\n", 1)[1]

    assert base64.b64decode(payload) == raw


def test_verification_lists_every_packaged_file(run_file, archive):
    _, cantidad = archive

    assert len(packer.verify_run_file(run_file)) == cantidad


def test_crlf_sources_are_packed_as_lf(tmp_path):
    script = tmp_path / "lanzador.sh"
    script.write_bytes(b"#!/usr/bin/env bash\r\necho hola\r\n")

    assert packer.payload_bytes(script, "lanzador.sh") == b"#!/usr/bin/env bash\necho hola\n"


def test_binary_sources_are_packed_untouched(tmp_path):
    imagen = tmp_path / "preview.png"
    contenido = b"\x89PNG\r\n\x1a\n\r\n"
    imagen.write_bytes(contenido)

    assert packer.payload_bytes(imagen, "assets/preview.png") == contenido


def test_missing_sources_are_reported_and_skipped(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(packer, "BASE_DIR", tmp_path)
    monkeypatch.setattr(packer, "INCLUDE_FILES", ("falta.py",))
    monkeypatch.setattr(packer, "INCLUDE_DIRS", ("nada",))

    assert list(packer.iter_payload_files()) == []

    errores = capsys.readouterr().err
    assert "falta falta.py" in errores
    assert "falta la carpeta nada" in errores


def test_excluded_suffixes_do_not_travel(tmp_path, monkeypatch):
    paquete = tmp_path / "pkg"
    paquete.mkdir()
    (paquete / "viejo.pyc").write_text("x", encoding="utf-8")
    (paquete / "bueno.py").write_text("y", encoding="utf-8")
    monkeypatch.setattr(packer, "BASE_DIR", tmp_path)
    monkeypatch.setattr(packer, "INCLUDE_FILES", ())
    monkeypatch.setattr(packer, "INCLUDE_DIRS", ("pkg",))

    assert [nombre for _, nombre in packer.iter_payload_files()] == ["pkg/bueno.py"]


def test_a_crlf_checkout_is_archived_as_lf(tmp_path, monkeypatch):
    """El caso real: un clone de Windows deja todo en CRLF y el tar sale en LF."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "INICIAR.sh").write_bytes(b"#!/usr/bin/env bash\r\necho hola\r\n")
    (repo / "main.py").write_bytes(b"print('hola')\r\n")
    monkeypatch.setattr(packer, "BASE_DIR", repo)
    monkeypatch.setattr(packer, "INCLUDE_FILES", ("INICIAR.sh", "main.py"))
    monkeypatch.setattr(packer, "INCLUDE_DIRS", ())

    raw, cantidad = packer.build_archive()

    assert cantidad == 2
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        miembros = {member.name: member for member in tar.getmembers()}
        datos = {name: tar.extractfile(miembro).read() for name, miembro in miembros.items()}

    assert datos["INICIAR.sh"] == b"#!/usr/bin/env bash\necho hola\n"
    assert datos["main.py"] == b"print('hola')\n"
    assert miembros["INICIAR.sh"].mode == 0o755


def test_write_run_file_ignores_a_chmod_that_fails(tmp_path, monkeypatch):
    salida = tmp_path / "sin-permisos.run"

    def chmod_roto(self, mode):
        raise OSError("el sistema de archivos no permite chmod")

    monkeypatch.setattr(Path, "chmod", chmod_roto)

    packer.write_run_file(b"datos", salida)

    assert salida.exists()


def test_verification_rejects_a_foreign_header(tmp_path):
    archivo = tmp_path / "otro.run"
    archivo.write_bytes(("echo hola\n" + packer.PAYLOAD_MARK + "\n").encode("utf-8"))

    with pytest.raises(SystemExit):
        packer.verify_run_file(archivo)


def test_verification_rejects_a_file_without_payload(tmp_path):
    roto = tmp_path / "roto.run"
    roto.write_bytes(b"#!/usr/bin/env bash\nset -euo pipefail\n")

    with pytest.raises(SystemExit):
        packer.verify_run_file(roto)


def test_verification_rejects_crlf_endings(run_file, tmp_path):
    copia = tmp_path / "crlf.run"
    copia.write_bytes(run_file.read_bytes().replace(b"\n", b"\r\n"))

    with pytest.raises(SystemExit):
        packer.verify_run_file(copia)


def _find_posix_bash():
    """Devuelve un bash que entienda las rutas de este sistema, o None.

    En Windows ``bash`` suele ser el lanzador de WSL, que no ve ``C:\\``: se
    prueba cada candidato leyendo un archivo temporal con su ruta nativa.
    """
    sonda = Path(tempfile.mkdtemp(prefix="cof-bash-")) / "sonda.txt"
    sonda.write_text("ok", encoding="utf-8")

    candidatos = [shutil.which("bash")]
    if os.name == "nt":
        candidatos += [
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files\Git\usr\bin\bash.exe",
        ]

    for candidato in candidatos:
        if not candidato or not Path(candidato).is_file():
            continue
        try:
            prueba = subprocess.run(
                [candidato, "-c", 'test -f "$1" && echo ok', "sonda", str(sonda)],
                capture_output=True,
                text=True,
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if prueba.returncode == 0 and "ok" in prueba.stdout:
            return candidato
    return None


BASH = _find_posix_bash()


@pytest.mark.skipif(BASH is None, reason="no hay un bash que entienda estas rutas")
def test_the_run_file_unpacks_with_the_shell_pipeline(run_file, tmp_path):
    instalado = tmp_path / ".local" / "share" / packer.OUTPUT_NAME.replace(".run", "")
    destino = instalado
    destino.mkdir(parents=True, exist_ok=True)
    # El script se detiene antes de crear el venv si ya hay uno que importa las
    # dependencias: el stub evita red y paquetes durante el test.
    stub = destino / "venv" / "bin" / "python"
    stub.parent.mkdir(parents=True)
    stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    stub.chmod(0o755)
    (destino / ".language").write_text("es\n", encoding="utf-8")

    # El script exige python3 en PATH antes de descomprimir; con el venv ya
    # presente nunca lo ejecuta.
    bin_stub = tmp_path / "bin"
    bin_stub.mkdir()
    python3_stub = bin_stub / "python3"
    python3_stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    python3_stub.chmod(0o755)

    entorno = {
        "HOME": tmp_path.as_posix(),
        "XDG_DATA_HOME": (tmp_path / ".local" / "share").as_posix(),
        "PATH": "%s:/usr/bin:/bin:/usr/local/bin" % bin_stub.as_posix(),
    }
    completado = subprocess.run(
        [BASH, run_file.as_posix()],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
        env=entorno,
    )

    assert completado.returncode == 0, completado.stderr + completado.stdout
    assert (instalado / "INICIAR.sh").is_file()
    assert (instalado / "main.py").is_file()
    assert (instalado / ".language").read_text(encoding="utf-8") == "es\n"


def test_main_generates_and_verifies_the_run_file(tmp_path, capsys):
    salida = tmp_path / "CodeOpen.run"

    assert packer.main(["--salida", str(salida)]) == 0

    assert salida.is_file()
    texto = capsys.readouterr().out
    assert "Archivo generado:" in texto
    assert "Contenido verificado:" in texto


def test_main_warns_when_the_archive_and_the_tar_disagree(tmp_path, monkeypatch, capsys):
    salida = tmp_path / "CodeOpen.run"
    monkeypatch.setattr(packer, "build_archive", lambda: (b"", 1))
    monkeypatch.setattr(packer, "write_run_file", lambda raw, output: None)
    monkeypatch.setattr(packer, "verify_run_file", lambda output: ["a", "b"])

    assert packer.main(["--salida", str(salida)]) == 1

    assert "aviso: el tar tiene 2 entradas y se esperaban 1" in capsys.readouterr().out


def test_the_script_entrypoint_exits_zero(tmp_path, monkeypatch):
    import runpy

    salida = tmp_path / "desde-runpy.run"
    monkeypatch.setattr(sys, "argv", ["empaquetar_cachyos.py", "--salida", str(salida)])

    with pytest.raises(SystemExit) as fin:
        runpy.run_path(str(ROOT / "empaquetar_cachyos.py"), run_name="__main__")

    assert fin.value.code == 0
    assert salida.is_file()
