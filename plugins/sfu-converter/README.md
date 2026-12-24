# sfu-converter plugin

Claude Code and Codex plugin for generating Siberian Federal University (СФУ) academic documents in
V2 TXT syntax and converting them to DOCX via the `sfu-converter` CLI.

## What it does

Triggers when the user asks for an SFU-formatted document. The matching profile skill shows the
document's **heading structure**, asks **who writes the opening sections** (user-provided vs
generated), writes V2 TXT, lints with `sfu-converter lint`, fixes error-level diagnostics, then converts with
`sfu-converter convert`.

## Skills

| Skill             | Document type                                    | Profile                          |
|-------------------|--------------------------------------------------|----------------------------------|
| `sfu-common`      | Shared syntax, lint/convert loop, diagnostics    | (base, loads with any profile)   |
| `sfu-report-lab`  | Лабораторная / практическая / проектная (default)| `lab_practical_project_reports`  |
| `sfu-coursework`  | Курсовая работа / курсовой проект                | `coursework`                     |
| `sfu-vkr`         | ВКР / диплом / магистерская диссертация          | `graduation_qualification_work`  |
| `sfu-research`    | Отчёт о НИР                                       | `research_reports`               |
| `sfu-practice`    | Отчёт по практике                                | `practice_reports`               |
| `sfu-small-works` | Реферат / контрольная / РГЗ / эссе               | `small_written_works`            |

Shared, profile-independent material lives in [`references/`](references/): `v2-syntax.md`,
`diagnostics.md`, `cli.md`, `metadata.md`. Profile skills stay short and link to these.

## Install in Codex

Primary route (fixed release 0.4.0): `python -m pip install --upgrade sfu-converter`, then
`python -m sfu_converter agents install --only codex`. The wheel includes all skill files,
references, launcher and `template1.docx`; registration uses these installed resources without
cloning or fetching a separate GitHub plugin. Release 0.3.0 on PyPI lacks these plugin files;
until 0.4.0 is published, install the locally built wheel instead.

Alternative source installation:

From the repository clone, run `powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1`
on Windows, or `sh install.sh` on macOS/Linux. Python 3.10+, Codex and network access to install
Python dependencies are required. Missing Python produces a Russian error instead of starting
an automatic Python installation.

The script installs a private converter runtime, stages only plugin assets/instructions,
bundles `template1.docx`, and registers a local Codex marketplace. Restart Codex and use
`$sfu-converter` in any report project. No global command or project template copy is required.
The installed skill's `runtime.md` supplies the exact launcher command. Use it for every CLI
example in the profile references. The launcher keeps the current project as its working directory.

Claude Code and standalone CLI workflows remain available through
`sfu-converter agents install --only claude` and pipx respectively.
See the repository's `docs/installation.md` for the complete instructions.

## Usage

```text
сделай лабу №3 на тему «Реализация REST API на FastAPI».
Студент: Иванов И. И., группа КИ22-01, руководитель Петров А. В., год 2025.
```

The right profile skill auto-triggers, shows the heading structure, asks how to fill the first
sections, writes TXT, lints, and converts.
