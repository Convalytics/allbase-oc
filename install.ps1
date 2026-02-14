param(
    [switch]$NoOnboard,
    [string]$Source = $env:ALLBASE_SOURCE,
    [string]$AllbaseHome = $(if ($env:ALLBASE_HOME) { $env:ALLBASE_HOME } else { Join-Path $HOME ".allbase" }),
    [string]$BinDir = $(if ($env:ALLBASE_BIN_DIR) { $env:ALLBASE_BIN_DIR } else { Join-Path (Join-Path $HOME ".allbase") "bin" }),
    [string]$RepoUrl = $env:ALLBASE_REPO_URL
)

$ErrorActionPreference = "Stop"

function Log($Message) {
    Write-Host "[allbase-install] $Message"
}

function Warn($Message) {
    Write-Warning "[allbase-install] $Message"
}

function Require-Command($Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Missing required command: $Name"
    }
}

Require-Command "python"

if (-not (Get-Command "docker" -ErrorAction SilentlyContinue)) {
    Warn "Docker was not found in PATH."
    Warn "Install Docker Desktop before running full Allbase workflows."
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Source -and (Test-Path (Join-Path $scriptDir "pyproject.toml")) -and (Test-Path (Join-Path $scriptDir "allbase"))) {
    $Source = $scriptDir
}
if (-not $Source -and $RepoUrl) {
    $Source = $RepoUrl
}
if (-not $Source) {
    throw "No install source found. Use -Source or set ALLBASE_REPO_URL."
}

$tmpDir = $null
try {
    $sourceDir = $Source
    if (-not (Test-Path $sourceDir -PathType Container)) {
        Require-Command "git"
        $tmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("allbase-install-" + [System.Guid]::NewGuid().ToString("N"))
        $null = New-Item -ItemType Directory -Path $tmpDir -Force
        Log "Cloning source from $Source"
        git clone --depth 1 $Source (Join-Path $tmpDir "src") | Out-Null
        $sourceDir = Join-Path $tmpDir "src"
    }

    if (-not (Test-Path (Join-Path $sourceDir "pyproject.toml"))) {
        throw "Invalid source, missing pyproject.toml: $sourceDir"
    }

    $null = New-Item -ItemType Directory -Force -Path $AllbaseHome
    $null = New-Item -ItemType Directory -Force -Path $BinDir
    $null = New-Item -ItemType Directory -Force -Path (Join-Path $AllbaseHome "docker")
    $null = New-Item -ItemType Directory -Force -Path (Join-Path $AllbaseHome "templates")
    $null = New-Item -ItemType Directory -Force -Path (Join-Path $AllbaseHome "backups")
    $sourceTarget = Join-Path $AllbaseHome "src\allbase"
    if (Test-Path $sourceTarget) {
        Remove-Item -Recurse -Force $sourceTarget
    }
    $null = New-Item -ItemType Directory -Force -Path (Join-Path $AllbaseHome "src")
    Log "Copying Allbase source"
    Copy-Item (Join-Path $sourceDir "allbase") $sourceTarget -Recurse -Force

    $composeSource = Join-Path $sourceDir "docker\docker-compose.safe.yml"
    $templateSource = Join-Path $sourceDir "templates\config.v1.yaml"
    if (Test-Path $composeSource) {
        Copy-Item $composeSource (Join-Path $AllbaseHome "docker\docker-compose.safe.yml") -Force
    }
    if (Test-Path $templateSource) {
        Copy-Item $templateSource (Join-Path $AllbaseHome "templates\config.v1.yaml") -Force
    }

    $wrapperCmdPath = Join-Path $BinDir "allbase.cmd"
    @"
@echo off
set ALLBASE_HOME=%ALLBASE_HOME%
if "%ALLBASE_HOME%"=="" set ALLBASE_HOME=$AllbaseHome
if "%ALLBASE_CONFIG_PATH%"=="" set ALLBASE_CONFIG_PATH=%ALLBASE_HOME%\config.yaml
if "%ALLBASE_COMPOSE_FILE%"=="" set ALLBASE_COMPOSE_FILE=%ALLBASE_HOME%\docker\docker-compose.safe.yml
if "%ALLBASE_TEMPLATE_PATH%"=="" set ALLBASE_TEMPLATE_PATH=%ALLBASE_HOME%\templates\config.v1.yaml
if "%ALLBASE_BACKUPS_DIR%"=="" set ALLBASE_BACKUPS_DIR=%ALLBASE_HOME%\backups
if "%ALLBASE_WORKSPACE_PATH%"=="" set ALLBASE_WORKSPACE_PATH=%USERPROFILE%\allbase-workspace
if "%PYTHONPATH%"=="" (
  set PYTHONPATH=%ALLBASE_HOME%\src
) else (
  set PYTHONPATH=%ALLBASE_HOME%\src;%PYTHONPATH%
)
cd /d %ALLBASE_HOME%\src
python -m allbase %*
"@ | Set-Content -Path $wrapperCmdPath -Encoding ASCII

    if (-not $NoOnboard) {
        Log "Running onboarding"
        & $wrapperCmdPath init --quick
        & $wrapperCmdPath doctor
    }

    Log "Install complete."
    Log "Binary: $wrapperCmdPath"
    Log "Next: allbase up ; allbase onboard ; allbase status"
    Log "Try: allbase --help"
    Warn "Add to PATH if needed: $BinDir"
}
finally {
    if ($tmpDir -and (Test-Path $tmpDir)) {
        Remove-Item -Recurse -Force $tmpDir
    }
}
