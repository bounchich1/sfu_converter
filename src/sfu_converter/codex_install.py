"""Install the local converter and a self-contained Codex skill. Bootstrap uses stdlib only."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import venv
from pathlib import Path
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[2]
MARKETPLACE = "sfu-converter-local"
PLUGIN_ID = "sfu-converter@" + MARKETPLACE


class InstallError(Exception):
    pass


def run(command, *, capture=False, env=None, cwd=None):
    environment = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    environment.pop("PYTHONHOME", None)
    environment.pop("PYTHONPATH", None)
    environment.update(env or {})
    result = subprocess.run(list(map(str, command)), capture_output=capture, env=environment, cwd=cwd, check=False)
    if result.returncode:
        raise InstallError(
            f"Не удалось выполнить {Path(command[0]).name} {' '.join(map(str, command[1:3]))}. "
            "Проверьте сообщение выше и доступ к сети; затем повторите установку."
        )
    if capture:
        try:
            return json.loads(result.stdout.decode("utf-8-sig"))
        except (UnicodeError, ValueError, AttributeError):
            raise InstallError(
                "Команда установки вернула некорректный JSON. Обновите Codex и повторите установку."
            ) from None
    return None


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".pending")
    temporary.write_text(json.dumps(value, ensure_ascii=True, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def source_files(source):
    files = [
        source / name
        for name in (
            "pyproject.toml",
            "templates/template1.docx",
            "setup.py",
            "MANIFEST.in",
            "scripts/install_codex.py",
            "install.ps1",
            "install.sh",
        )
        if (source / name).is_file()
    ]
    for folder in ("src/sfu_converter", "plugins/sfu-converter"):
        files.extend(
            p
            for p in (source / folder).rglob("*")
            if p.is_file()
            and not p.is_symlink()
            and "__pycache__" not in p.parts
            and p.suffix in {".py", ".md", ".json", ".yaml", ".docx"}
        )
    return sorted(files)


def source_hash(source):
    checksum = hashlib.sha256()
    checksum.update((sys.version + sys.platform).encode())
    for file in source_files(source):
        checksum.update(file.relative_to(source).as_posix().encode())
        checksum.update(b"\0")
        checksum.update(file.read_bytes())
    return checksum.hexdigest()


def plugin_hash(path):
    checksum = hashlib.sha256()
    for file in sorted(path.rglob("*")):
        if file.is_file() and "__pycache__" not in file.parts:
            checksum.update(file.relative_to(path).as_posix().encode())
            checksum.update(b"\0")
            checksum.update(file.read_bytes())
    return checksum.hexdigest()


def default_directory():
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    return base / "sfu-converter/installation"


def claim_directory(path):
    path = path.expanduser().resolve()
    marker = path / ".sfu-installer.json"
    if path == path.parent or path == ROOT or path.is_symlink():
        raise InstallError("Выберите отдельную папку установки, не корень диска и не папку клона.")
    if path.exists() and any(path.iterdir()) and not marker.exists():
        raise InstallError("Папка установки уже содержит посторонние файлы. Укажите другую через --install-dir.")
    if marker.exists() and json.loads(marker.read_text(encoding="utf-8")).get("owner") != "sfu-converter":
        raise InstallError("Папка принадлежит другому установщику. Укажите другую папку установки.")
    write_json(marker, {"owner": "sfu-converter"})
    return path


def find_codex(explicit=None):
    candidates = [explicit, os.environ.get("CODEX_CLI_PATH"), shutil.which("codex"), shutil.which("codex.exe")]
    if sys.platform == "darwin":
        candidates += [
            "/Applications/Codex.app/Contents/Resources/codex",
            str(Path.home() / "Applications/Codex.app/Contents/Resources/codex"),
        ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate).resolve())
    powershell = shutil.which("powershell.exe") if os.name == "nt" else None
    if powershell:
        script = (
            "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false); "
            "$app = Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1; "
            "if ($app) { [Console]::Write((Join-Path $app.InstallLocation 'app/resources/codex.exe')) }"
        )
        try:
            result = subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                timeout=15,
                check=False,
            )
            candidate = result.stdout.decode("utf-8", "replace").strip()
            if result.returncode == 0 and candidate and Path(candidate).is_file():
                return candidate
        except (OSError, subprocess.TimeoutExpired):
            pass
    raise InstallError(
        "Codex не найден. Установите и откройте Codex, затем повторите установку "
        "или укажите путь через --codex (PowerShell: -CodexPath)."
    )


def prepare_runtime(source, release, version):
    runtime = release / "runtime"
    python = runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    marker = runtime / ".sfu-ready"
    if not python.is_file():
        if runtime.exists() and any(runtime.iterdir()):
            raise InstallError("Окружение Python повреждено. Укажите новую папку через --install-dir.")
        print("Создаю отдельное окружение Python…", flush=True)
        venv.EnvBuilder(with_pip=True).create(runtime)
    if not marker.exists():
        print("Устанавливаю конвертер из локального клона и его зависимости…", flush=True)
        run(
            [python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", source],
            env={"SETUPTOOLS_SCM_PRETEND_VERSION_FOR_SFU_CONVERTER": version},
        )
    run([python, "-m", "pip", "check"])
    run(
        [
            python,
            "-c",
            "import docx, PIL; from sfu_converter.runtime_resources import packaged_template_bytes; "
            "assert packaged_template_bytes('template1.docx')",
        ]
    )
    run([python, "-m", "sfu_converter.cli", "list-profiles", "--format", "json"], capture=True)
    marker.write_text("ready", encoding="ascii")
    return python


def check_codex(codex):
    result = subprocess.run([codex, "plugin", "add", "--help"], capture_output=True, check=False)
    if result.returncode:
        raise InstallError("Обновите Codex: для установки плагина нужна поддержка команды codex plugin add.")


def stage_plugin(source, release, python, version, *, bundle=None, module_root=None):
    target = release / "plugin"
    source_plugin = bundle or source / "plugins/sfu-converter"
    if not target.exists():
        for file in source_plugin.rglob("*"):
            if (
                file.is_file()
                and not file.is_symlink()
                and "__pycache__" not in file.parts
                and file.suffix in {".py", ".md", ".json", ".yaml", ".docx"}
            ):
                destination = target / file.relative_to(source_plugin)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, destination)
    manifest_path = target / ".codex-plugin/plugin.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["version"] = version
    write_json(manifest_path, manifest)
    template = target / "assets/template1.docx"
    template.parent.mkdir(parents=True, exist_ok=True)
    if module_root is None:
        module_root = run(
            [
                python,
                "-c",
                "import json, pathlib, sfu_converter; "
                "print(json.dumps(str(pathlib.Path(sfu_converter.__file__).parent.parent)))",
            ],
            capture=True,
        )
    launcher = target / "scripts/run_converter.py"
    write_json(
        target / "runtime.json", {"python": str(python), "template": str(template), "module_root": str(module_root)}
    )
    command = (
        "& " + " ".join("'" + str(p).replace("'", "''") + "'" for p in (python, launcher))
        if os.name == "nt"
        else shlex.join([str(python), str(launcher)])
    )
    (target / "codex-skills/sfu-converter/runtime.md").write_text(
        "# Установленное окружение\n\n"
        "Все команды `sfu-converter` в инструкциях и профилях запускайте с этим префиксом:\n\n"
        f"```{'powershell' if os.name == 'nt' else 'sh'}\n{command} list-profiles --format json\n```\n\n"
        "Заменяйте `list-profiles` нужной командой и аргументами. Не ищите глобальный CLI, "
        "не активируйте venv и не устанавливайте пакеты при каждом отчёте.\n\n"
        "Рабочий каталог — текущий проект пользователя. Сохраняйте TXT, DOCX и изображения в нём, "
        "не в папке плагина или окружения. Передавайте `--workdir` с абсолютным путём проекта. "
        "Относительные пути входных файлов и изображений относятся к проекту.\n\n"
        f"Поставляемый шаблон: `{template}`. При `convert` без `--template` launcher сам выбирает "
        "этот файл и добавляет `--skip-generated-front-matter`. Для своего шаблона используйте "
        "`--template <абсолютный путь> --skip-generated-front-matter`.\n\n"
        "Явный выбор шаблона пользователем уже является ответом; повторно подтверждать его не нужно. "
        "Содержимое первых разделов и персональные данные берите из запроса; не выдумывайте их.\n",
        encoding="utf-8",
    )
    return target


def register_plugin(codex, installation, plugin, version):
    marketplace = installation / "marketplace"
    write_json(
        marketplace / ".agents/plugins/marketplace.json",
        {
            "name": MARKETPLACE,
            "interface": {"displayName": "SFU Converter"},
            "plugins": [
                {
                    "name": "sfu-converter",
                    "source": {"source": "local", "path": "./" + plugin.relative_to(marketplace).as_posix()},
                    "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                    "category": "Productivity",
                }
            ],
        },
    )
    run([codex, "plugin", "marketplace", "add", marketplace, "--json"], capture=True)
    listing = run([codex, "plugin", "list", "--marketplace", MARKETPLACE, "--json"], capture=True)
    current = next(
        (
            p
            for p in listing.get("installed", [])
            if p.get("pluginId") == PLUGIN_ID and p.get("enabled") and p.get("version") == version
        ),
        None,
    )
    home = str(Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve())
    receipt_path = installation / ("codex-" + hashlib.sha256(home.encode()).hexdigest()[:16] + ".json")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.exists() else {}
    cached = Path(receipt.get("installedPath", installation / ".not-installed"))
    fingerprint = plugin_hash(plugin)
    if current and cached.is_dir() and receipt.get("source_hash") == fingerprint and plugin_hash(cached) == fingerprint:
        print("Та же версия уже установлена; проверенные файлы используются повторно.", flush=True)
    else:
        installed = run([codex, "plugin", "add", PLUGIN_ID, "--json"], capture=True)
        cached = Path(installed["installedPath"])
        write_json(receipt_path, {**installed, "source_hash": fingerprint})
    listing = run([codex, "plugin", "list", "--marketplace", MARKETPLACE, "--json"], capture=True)
    if not any(
        p.get("pluginId") == PLUGIN_ID and p.get("version") == version and p.get("enabled")
        for p in listing.get("installed", [])
    ):
        raise InstallError("Codex не подтвердил установку и включение плагина. Проверьте раздел Plugins.")
    if (
        not (cached / "codex-skills/sfu-converter/SKILL.md").is_file()
        or not (cached / "assets/template1.docx").is_file()
    ):
        raise InstallError("В установленном плагине отсутствует навык или template1.docx.")
    return cached


def execute(args, source=ROOT):
    if sys.version_info < (3, 10):  # noqa: UP036 - bootstrap checks the actual user interpreter
        raise InstallError("Нужен Python 3.10 или новее. Установите Python с python.org и повторите команду.")
    for name in ("templates/template1.docx", "src/sfu_converter/templates/template1.docx"):
        try:
            with ZipFile(source / name) as archive:
                if archive.testzip() or "word/document.xml" not in archive.namelist():
                    raise BadZipFile()
        except (OSError, BadZipFile):
            raise InstallError(f"Шаблон {name} отсутствует или повреждён. Повторно скачайте репозиторий.") from None
    if (source / "templates/template1.docx").read_bytes() != (
        source / "src/sfu_converter/templates/template1.docx"
    ).read_bytes():
        raise InstallError("Копии template1.docx различаются. Синхронизируйте шаблон в templates и Python-пакете.")
    codex = find_codex(args.codex)
    check_codex(codex)
    installation = claim_directory(Path(args.install_dir) if args.install_dir else default_directory())
    fingerprint = source_hash(source)
    base_version = json.loads((source / "plugins/sfu-converter/.codex-plugin/plugin.json").read_text(encoding="utf-8"))[
        "version"
    ]
    version = base_version + "+" + fingerprint[:12]
    release = installation / "marketplace/releases" / fingerprint[:20]
    release.mkdir(parents=True, exist_ok=True)
    python = prepare_runtime(source, release, base_version)
    plugin = stage_plugin(source, release, python, version)
    cached = register_plugin(codex, installation, plugin, version)
    print(
        f"\nSFU Converter установлен и включён в Codex.\nНавык: {cached}\n"
        "Шаблон template1.docx включён. Перезапустите Codex и вызовите $sfu-converter.",
        flush=True,
    )
    return cached


def execute_installed(args):
    """Register a wheel-installed package; pip has already installed its dependencies."""
    from sfu_converter import __version__

    package = Path(__file__).resolve().parent
    bundle = package / "plugin_bundle"
    if not bundle.is_dir() and (ROOT / "plugins/sfu-converter").is_dir():
        bundle = ROOT / "plugins/sfu-converter"  # editable development checkout
    if not (bundle / ".codex-plugin/plugin.json").is_file() or not (bundle / "assets/template1.docx").is_file():
        raise InstallError(
            "В установленном пакете нет файлов плагина или template1.docx. "
            "Обновите sfu-converter до выпуска с поддержкой полной установки в Codex."
        )
    codex = find_codex(args.codex)
    check_codex(codex)
    run(
        [
            sys.executable,
            "-c",
            "import docx, PIL; from sfu_converter.runtime_resources import packaged_template_bytes; "
            "assert packaged_template_bytes('template1.docx')",
        ]
    )
    checksum = hashlib.sha256()
    checksum.update((plugin_hash(package) + plugin_hash(bundle) + __version__ + sys.executable + sys.version).encode())
    fingerprint = checksum.hexdigest()
    installation = claim_directory(Path(args.install_dir) if args.install_dir else default_directory())
    release = installation / "marketplace/releases" / fingerprint[:20]
    release.mkdir(parents=True, exist_ok=True)
    base_version = json.loads((bundle / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))["version"]
    version = base_version + "+" + fingerprint[:12]
    plugin = stage_plugin(ROOT, release, Path(sys.executable), version, bundle=bundle, module_root=package.parent)
    cached = register_plugin(codex, installation, plugin, version)
    print(
        f"SFU Converter установлен в Codex из Python-пакета {__version__}. "
        "Навык и template1.docx включены. Перезапустите Codex.",
        flush=True,
    )
    return cached


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Установить SFU Converter и шаблон в Codex из локального клона.")
    parser.add_argument("--codex")
    parser.add_argument("--install-dir")
    parser.add_argument("--from-package", action="store_true", help="Использовать установленный pip-пакет без клона")
    try:
        args = parser.parse_args(argv)
        if args.from_package:
            execute_installed(args)
        else:
            execute(args)
        return 0
    except InstallError as error:
        print(f"Установка не завершена: {error}", file=sys.stderr)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        print(
            "Установка не завершена: не удалось прочитать или записать необходимые файлы. "
            "Проверьте права доступа, наличие pip/venv (Linux: python3-venv) и целостность пакета; "
            "закройте Codex и повторите команду.",
            file=sys.stderr,
        )
    except KeyboardInterrupt:
        print("Установка отменена. Её можно запустить повторно той же командой.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
