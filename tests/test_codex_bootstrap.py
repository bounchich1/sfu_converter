from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document

ROOT = Path(__file__).resolve().parents[1]


def installer():
    from sfu_converter import codex_install

    return codex_install


def test_unowned_destination_and_missing_codex_are_actionable(tmp_path, monkeypatch):
    bootstrap = installer()
    target = tmp_path / "user data"
    target.mkdir()
    (target / "notes.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(bootstrap.InstallError, match="посторонние файлы"):
        bootstrap.claim_directory(target)
    monkeypatch.delenv("CODEX_CLI_PATH", raising=False)
    monkeypatch.setattr(bootstrap.shutil, "which", lambda _: None)
    monkeypatch.setattr(bootstrap.sys, "platform", "win32")
    with pytest.raises(bootstrap.InstallError, match="Codex не найден"):
        bootstrap.find_codex()
    assert (target / "notes.txt").read_text(encoding="utf-8") == "keep"


def test_corrupt_template_is_rejected_before_installation(tmp_path):
    bootstrap = installer()
    source = tmp_path / "clone"
    (source / "templates").mkdir(parents=True)
    (source / "templates/template1.docx").write_bytes(b"not a docx")
    with pytest.raises(bootstrap.InstallError, match="повреждён"):
        bootstrap.execute(argparse.Namespace(codex=None, install_dir=str(tmp_path / "install")), source)
    assert not (tmp_path / "install").exists()


def test_all_shipped_default_template_copies_match():
    assert (
        (ROOT / "templates/template1.docx").read_bytes()
        == (ROOT / "src/sfu_converter/templates/template1.docx").read_bytes()
        == (ROOT / "plugins/sfu-converter/assets/template1.docx").read_bytes()
    )


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell entry point")
def test_missing_python_has_russian_error_and_no_traceback(tmp_path):
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ROOT / "install.ps1"),
            "-PythonPath",
            str(tmp_path / "missing-python.exe"),
            "-InstallDirectory",
            str(tmp_path / "install"),
        ],
        capture_output=True,
        timeout=30,
    )
    assert result.returncode != 0
    error = result.stderr.decode("utf-8")
    assert "Не найден Python 3.10" in error
    assert "python.org" in error and "Traceback" not in error
    assert not (tmp_path / "install").exists()


@pytest.mark.skipif(not shutil.which("codex"), reason="Codex CLI integration requires Codex")
def test_clean_clone_installs_plugin_and_converts_all_skill_profiles(tmp_path):
    wheels = Path(os.environ.get("SFU_TEST_WHEELHOUSE", ROOT / "dist_verify/installer-wheels"))
    if not wheels.is_dir():
        pytest.skip("Set SFU_TEST_WHEELHOUSE to downloaded build/runtime wheels for offline installation")
    bootstrap = installer()
    clone = tmp_path / "клон с пробелами"
    for file in bootstrap.source_files(ROOT) + [
        ROOT / "README.md",
        ROOT / "scripts/install_codex.py",
        ROOT / "install.ps1",
        ROOT / "install.sh",
    ]:
        destination = clone / file.relative_to(ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, destination)
    assert not (clone / ".git").exists()
    home, managed, project = tmp_path / "codex", tmp_path / "managed", tmp_path / "отчёты"
    home.mkdir()
    project.mkdir()
    env = {
        **os.environ,
        "CODEX_HOME": str(home),
        "PIP_NO_INDEX": "1",
        "PIP_FIND_LINKS": str(wheels),
        "PYTHONUTF8": "0",
        "PYTHONIOENCODING": "cp1251",
    }
    codex = shutil.which("codex")
    if sys.platform == "win32":
        command = [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(clone / "install.ps1"),
            "-PythonPath",
            sys.executable,
            "-CodexPath",
            codex,
            "-InstallDirectory",
            str(managed),
        ]
    else:
        command = [
            sys.executable,
            str(clone / "scripts/install_codex.py"),
            "--codex",
            codex,
            "--install-dir",
            str(managed),
        ]
    installed = subprocess.run(command, cwd=project, env=env, capture_output=True, timeout=180)
    assert installed.returncode == 0, (
        installed.stdout.decode("utf-8", "replace"),
        installed.stderr.decode("utf-8", "replace"),
    )
    receipt = json.loads(next(managed.glob("codex-*.json")).read_text(encoding="utf-8"))
    cached = Path(receipt["installedPath"])
    assert (cached / "assets/template1.docx").read_bytes() == (ROOT / "templates/template1.docx").read_bytes()
    assert (cached / "codex-skills/sfu-converter/runtime.md").is_file()
    assert not any((cached / name).exists() for name in (".git", ".env", ".venv", "tests", "results"))
    repeat = subprocess.run(command, cwd=project, env=env, capture_output=True, timeout=90)
    assert repeat.returncode == 0, repeat.stderr.decode("utf-8", "replace")
    assert "используются повторно" in repeat.stdout.decode("utf-8")
    # No editable install: the clone is unavailable when the installed skill runs.
    moved = clone.with_name("клон перемещён")
    assert clone.resolve().is_relative_to(tmp_path.resolve()) and moved.resolve().is_relative_to(tmp_path.resolve())
    shutil.move(str(clone), str(moved))
    runtime = json.loads((cached / "runtime.json").read_text(encoding="utf-8"))
    runner = [runtime["python"], str(cached / "scripts/run_converter.py")]
    env.update(PATH=str(tmp_path / "empty-path"), PYTHONPATH=str(project))
    (project / "sfu_converter.py").write_text("raise RuntimeError('unrelated project module')", encoding="utf-8")
    shutil.copytree(ROOT / "images", project / "images")
    profiles = [
        "lab_practical_project_reports",
        "practice_reports",
        "research_reports",
        "coursework",
        "graduation_qualification_work",
        "small_written_works",
        "common",
    ]
    for profile in profiles:
        input_path = project / (profile + ".txt")
        input_path.write_bytes((ROOT / "tests/fixtures/profiles" / profile / "input.txt").read_bytes())
        common = [
            "--input",
            str(input_path),
            "--profile",
            profile,
            "--syntax-version",
            "2",
            "--workdir",
            str(project),
            "--format",
            "json",
        ]
        lint = subprocess.run([*runner, "lint", *common], cwd=project, env=env, capture_output=True, timeout=30)
        lint_result = json.loads(lint.stdout.decode("utf-8"))
        assert lint.returncode == 0, lint_result
        output = project / (profile + ".docx")
        result = subprocess.run(
            [*runner, "convert", *common, "--output", str(output)],
            cwd=project,
            env=env,
            capture_output=True,
            timeout=30,
        )
        payload = json.loads(result.stdout.decode("utf-8"))
        assert result.returncode == 0, payload
        document = Document(output)
        assert any("СИБИРСКИЙ ФЕДЕРАЛЬНЫЙ" in p.text for p in document.paragraphs)
        assert document.tables and document.inline_shapes
        with ZipFile(output) as archive:
            assert archive.testzip() is None
            assert any(n.startswith("word/media/") for n in archive.namelist())
    assert not (project / "templates").exists()


@pytest.mark.skipif(not shutil.which("codex"), reason="Codex CLI integration requires Codex")
@pytest.mark.parametrize("install_mode", ["venv", "user"])
def test_pip_install_in_fresh_environment_registers_bundled_plugin_without_clone(tmp_path, install_mode):
    import venv

    wheel = ROOT / "dist_verify/release/sfu_converter-0.4.0-py3-none-any.whl"
    wheels = Path(os.environ.get("SFU_TEST_WHEELHOUSE", ROOT / "dist_verify/installer-wheels"))
    if not wheel.is_file() or not wheels.is_dir():
        pytest.skip("Build the release wheel and set SFU_TEST_WHEELHOUSE for the offline release test")
    with ZipFile(wheel) as archive:
        names = archive.namelist()
        assert "sfu_converter/plugin_bundle/.codex-plugin/plugin.json" in names
        assert "sfu_converter/plugin_bundle/assets/template1.docx" in names
        assert "sfu_converter/plugin_bundle/scripts/run_converter.py" in names
        assert sum(name.endswith("SKILL.md") for name in names) == 8
        assert not any(name.endswith("runtime.json") for name in names)
    runtime = tmp_path / "fresh Python"
    venv.EnvBuilder(with_pip=True, system_site_packages=install_mode == "user").create(runtime)
    python = runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    work = tmp_path / "проект без клона"
    work.mkdir()
    (tmp_path / "codex").mkdir()
    env = {
        **os.environ,
        "CODEX_HOME": str(tmp_path / "codex"),
        "LOCALAPPDATA": str(tmp_path / "local"),
        "XDG_DATA_HOME": str(tmp_path / "local"),
        "HOME": str(tmp_path / "home"),
        "PIP_NO_INDEX": "1",
        "PIP_FIND_LINKS": str(wheels),
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    # The repository and any editable source override are absent from this process's import path.
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONUSERBASE", None)
    pip_options = []
    expected_package_root = runtime
    if install_mode == "user":
        expected_package_root = tmp_path / "isolated user packages"
        env["PYTHONUSERBASE"] = str(expected_package_root)
        pip_options = ["--user", "--ignore-installed"]
    install = subprocess.run(
        [str(python), "-m", "pip", "install", *pip_options, str(wheel)],
        cwd=work,
        env=env,
        capture_output=True,
        timeout=120,
    )
    assert install.returncode == 0, install.stderr.decode("utf-8", "replace")
    check = subprocess.run([str(python), "-m", "pip", "check"], cwd=work, env=env, capture_output=True, timeout=20)
    if install_mode == "venv":
        assert check.returncode == 0, check.stdout
    command = [str(python), "-m", "sfu_converter", "agents", "install", "--only", "codex"]
    registration = subprocess.run(command, cwd=work, env=env, capture_output=True, timeout=60)
    assert registration.returncode == 0, (
        registration.stdout.decode("utf-8", "replace"),
        registration.stderr.decode("utf-8", "replace"),
    )
    managed = tmp_path / "local/sfu-converter/installation"
    if sys.platform == "darwin":
        managed = tmp_path / "home/Library/Application Support/sfu-converter/installation"
    receipt = json.loads(next(managed.glob("codex-*.json")).read_text(encoding="utf-8"))
    cached = Path(receipt["installedPath"])
    config = json.loads((cached / "runtime.json").read_text(encoding="utf-8"))
    assert Path(config["python"]) == python
    assert Path(config["module_root"]).is_relative_to(expected_package_root)
    receipt_path = next(managed.glob("codex-*.json"))
    original_receipt_time = receipt_path.stat().st_mtime_ns
    repeat = subprocess.run(command, cwd=work, env=env, capture_output=True, timeout=60)
    assert repeat.returncode == 0, repeat.stdout.decode("utf-8", "replace")
    assert receipt_path.stat().st_mtime_ns == original_receipt_time
    fixture = ROOT / "tests/fixtures/profiles/lab_practical_project_reports/input.txt"
    input_path, output_path = work / "лабораторная.txt", work / "отчёт.docx"
    input_path.write_bytes(fixture.read_bytes())
    shutil.copytree(ROOT / "images", work / "images")
    result = subprocess.run(
        [
            str(python),
            str(cached / "scripts/run_converter.py"),
            "convert",
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--workdir",
            str(work),
            "--profile",
            "lab_practical_project_reports",
            "--format",
            "json",
        ],
        cwd=work,
        env=env,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout.decode("utf-8", "replace")
    assert json.loads(result.stdout.decode("utf-8"))["ok"]
    document = Document(output_path)
    assert document.inline_shapes and document.tables
    assert any("СИБИРСКИЙ ФЕДЕРАЛЬНЫЙ" in p.text for p in document.paragraphs)
    assert not list(work.glob("*.whl")) and not (work / "templates").exists()
