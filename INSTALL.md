# Allbase Install

This project is moving to an OpenClaw-style installer flow: one command to install, then guided onboarding.

## One-Liner Install (target public hosting)

macOS / Linux:

```bash
curl -fsSL https://your-domain-or-raw-url/install.sh | bash
```

Windows PowerShell:

```powershell
iwr -useb https://your-domain-or-raw-url/install.ps1 | iex
```

## Local Install (current repo)

macOS / Linux:

```bash
bash ./install.sh
```

Windows PowerShell:

```powershell
.\install.ps1
```

Skip onboarding during install:

```bash
bash ./install.sh --no-onboard
```

```powershell
.\install.ps1 -NoOnboard
```

## What the Installer Does

1. Checks prerequisites (`python`, warns if Docker missing).
2. Copies Allbase runtime source into `~/.allbase/src` (or `%USERPROFILE%\.allbase\src` on Windows).
3. Installs `allbase` wrapper binary (`~/.local/bin/allbase` on Unix, `%USERPROFILE%\.allbase\bin\allbase.cmd` on Windows by default).
4. Copies default runtime assets:
   - `docker-compose.safe.yml`
   - `config.v1.yaml`
5. Runs `allbase init --quick` (unless `--no-onboard`).
6. Runs `allbase doctor`.

## Prerequisites

- Python 3 (required)
- Docker Desktop / Docker Engine (required to run OpenClaw container)
- `pip` is not required for end users

## First Commands After Install

```bash
allbase --help
allbase setup
```

`allbase setup` runs:
- `init --quick`
- `up`
- `openclaw onboard` (or `openclaw configure` if onboarding skipped)
- restart (`down` + `up`)
- final `openclaw status --deep`

Use flags to skip parts when needed:

```bash
allbase setup --no-onboard
allbase setup --no-configure
allbase setup --no-restart
allbase setup --configure-after-onboard
```

During onboarding/configure, keep the setup lean:
- Skip optional dependency installs (for example Homebrew-based skill packages) unless you explicitly need those skills.

## Configure Models and API Keys

Use the built-in OpenClaw config flow through Allbase:

```bash
# with gateway running, this executes in the live gateway container
allbase openclaw configure
```

Common examples:

```bash
# Open dashboard URL in terminal output
allbase openclaw dashboard --no-open

# Standard container lifecycle
allbase up
allbase down
allbase status

# Force running in gateway container
allbase openclaw --gateway status

# Force one-off CLI container
allbase openclaw --run --help
```

## Hosting Notes

When you publish the public repository:

1. Host `install.sh` and `install.ps1` at stable URLs.
2. Set installer defaults to your public repo URL/domain (`ALLBASE_REPO_URL` can be used now).
3. Keep scripts versioned and backward compatible where possible.
