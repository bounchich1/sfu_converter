param(
    [string]$PythonPath,
    [string]$CodexPath,
    [string]$InstallDirectory
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)

function Find-Python {
    $candidates = @()
    if ($PythonPath) { $candidates += $PythonPath }
    else {
        $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
        if ($launcher) {
            foreach ($version in @('-3.14', '-3.13', '-3.12', '-3.11', '-3.10', '-3')) {
                try {
                    $candidate = & $launcher.Source $version -c 'import sys; print(sys.executable)' 2>$null
                    if ($LASTEXITCODE -eq 0 -and $candidate) { $candidates += "$candidate" }
                } catch { continue }
            }
        }
        foreach ($name in @('python.exe', 'python3.exe')) {
            $command = Get-Command $name -ErrorAction SilentlyContinue
            if ($command -and $command.Source -notlike '*Microsoft\WindowsApps\python*.exe') {
                $candidates += $command.Source
            }
        }
        foreach ($version in @('314', '313', '312', '311', '310')) {
            $candidates += (Join-Path $env:LOCALAPPDATA "Programs/Python/Python$version/python.exe")
            if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles "Python$version/python.exe") }
        }
    }
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            try {
                & $candidate -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>$null
                if ($LASTEXITCODE -eq 0) { return $candidate }
            } catch { continue }
        }
    }
    return $null
}

try {
    $python = Find-Python
    if (-not $python) {
        throw 'Не найден Python 3.10 или новее. Установите Python с https://www.python.org/downloads/ и включите Add python.exe to PATH. Откройте новый PowerShell и повторите команду.'
    }
    if (-not $CodexPath) {
        if ($env:CODEX_CLI_PATH) { $CodexPath = $env:CODEX_CLI_PATH }
        foreach ($name in @('codex.exe', 'codex')) {
            if (-not $CodexPath) {
                $command = Get-Command $name -ErrorAction SilentlyContinue
                if ($command) { $CodexPath = $command.Source }
            }
        }
        if (-not $CodexPath -and (Get-Command Get-AppxPackage -ErrorAction SilentlyContinue)) {
            $package = Get-AppxPackage -Name 'OpenAI.Codex' | Select-Object -First 1
            if ($package) {
                $candidate = Join-Path $package.InstallLocation 'app/resources/codex.exe'
                if (Test-Path -LiteralPath $candidate) { $CodexPath = $candidate }
            }
        }
    }
    $arguments = @((Join-Path $PSScriptRoot 'scripts/install_codex.py'))
    if ($CodexPath) { $arguments += @('--codex', $CodexPath) }
    if ($InstallDirectory) { $arguments += @('--install-dir', $InstallDirectory) }
    & $python @arguments
    if ($LASTEXITCODE -ne 0) { throw 'Смотрите сообщение выше. После исправления причины повторите ту же команду.' }
} catch {
    [Console]::Error.WriteLine('Не удалось установить SFU Converter: ' + $_.Exception.Message)
    exit 1
}
