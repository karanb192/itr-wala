# itr-wala installer - copies the skill into your agent's skills directory.
#
# Windows PowerShell blocks local scripts by default (ExecutionPolicy
# Restricted), so a fresh machine refuses to run this file. Bypass that for
# this one invocation - no permanent policy change:
#
#   powershell -ExecutionPolicy Bypass -File .\install.ps1
#   powershell -ExecutionPolicy Bypass -File .\install.ps1 all
#
# PREFERRED: clone the repo, read it, then run it from the checkout. The
# script installs the bytes you just reviewed and never touches the network:
#
#   .\install.ps1            # Claude Code
#   .\install.ps1 codex      # OpenAI Codex CLI
#   .\install.ps1 gemini     # Gemini CLI
#   .\install.ps1 all        # all of the above
#
# Scope: global (into $HOME) by default. Or install PROJECT-LOCAL, beside the
# documents the skill works on, so it exists only in that one project:
#
#   cd C:\Users\you\tax-2026; \path\to\itr-wala\install.ps1 -Here
#   .\install.ps1 -Project C:\Users\you\tax-2026 all
#
# Run outside a checkout, it clones $REPO - which every copy points at ITSELF,
# so an unattended run can never silently pull code nobody reviewed. Override:
#
#   $env:ITR_WALA_REF="<sha|tag|branch>"; .\install.ps1   # pin an exact reviewed commit
#   $env:ITR_WALA_NO_FETCH="1"; .\install.ps1             # refuse to fetch at all
#   $env:ITR_WALA_REPO="<url>"; .\install.ps1             # pull from a different repo

# --- Repo identity: the one line that differs between any two copies -------
# Everything else here is generic - it works unchanged in a fork AND in the
# original, because "the repo this script lives in" is the only thing that
# distinguishes them. DEFAULT_REPO must name THAT repo: an installer that
# defaults to a repo its operator does not control re-introduces exactly the
# trust-on-every-install problem the review-first workflow exists to remove.
# To pull from anywhere else, name it explicitly - e.g. the original project:
#   $env:ITR_WALA_REPO="https://github.com/karanb192/itr-wala.git"; .\install.ps1
$DEFAULT_REPO = "https://github.com/karanb192/itr-wala.git"   # point this at YOUR repo
# ---------------------------------------------------------------------------

$Repo = if ($env:ITR_WALA_REPO) { $env:ITR_WALA_REPO } else { $DEFAULT_REPO }
$Ref = if ($env:ITR_WALA_REF) { $env:ITR_WALA_REF } else { "" }
$Skill = "itr-wala"

# A failed copy, remove, or create must abort the install instead of being
# reported as a successful one. Cmdlets below opt back into SilentlyContinue
# only for best-effort cleanup of caches and temporary checkouts.
$ErrorActionPreference = "Stop"

# Windows PowerShell 5.1 can expand brackets in the inherited directory when
# starting -File. An interactive caller's Set-Location still takes precedence.
if ($PSVersionTable.PSEdition -eq "Desktop" -and -not $MyInvocation.Line -and
    ([Environment]::GetCommandLineArgs() -match '^-(f|fi|fil|file)$')) {
    Set-Location -LiteralPath ([Environment]::CurrentDirectory)
}

function Get-PythonCommand {
    # Return the first interpreter that is actually Python 3.9+. Presence on
    # PATH is not enough: `python` can be Python 2 or the Windows Store stub,
    # and `py` needs `-3` so the launcher cannot pick an unexpected version.
    $candidates = @(
        [pscustomobject]@{ File = "python3"; Args = @() },
        [pscustomobject]@{ File = "python"; Args = @() },
        [pscustomobject]@{ File = "py"; Args = @("-3") }
    )
    foreach ($candidate in $candidates) {
        $app = Get-Command $candidate.File -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $app) {
            continue
        }
        $candidate.File = $app.Source
        $probeArgs = @($candidate.Args) + @(
            "-c", "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)"
        )
        try {
            & $candidate.File @probeArgs *>$null
            if ($LASTEXITCODE -eq 0) {
                return $candidate
            }
        } catch {}
    }
    return $null
}

function Show-Usage {
    Write-Host "Usage: install.ps1 [--here | -Here | --project DIR | -Project DIR] [claude|codex|gemini|all]"
    Write-Host "  --here, -Here         install into the current directory (project-local)"
    Write-Host "  --project, -Project   install into DIR (project-local)"
    Write-Host "  default               install into `$HOME (global, all projects)"
}

function Assert-ProjectLocation {
    if ($PSVersionTable.PSEdition -ne "Desktop") { return }
    $inherited = [Environment]::CurrentDirectory
    $location = (Get-Location).ProviderPath
    if ($location -eq $inherited -or -not [WildcardPattern]::ContainsWildcardCharacters($inherited)) { return }
    # A 5.1 host can start -Command in PSHOME or a wildcard match. The script
    # cannot distinguish that fallback from a caller's deliberate Set-Location.
    try { $matched = $location -like $inherited }
    catch [System.Management.Automation.WildcardPatternException] { $matched = $false }
    if ($location -eq $PSHOME -or $matched) {
        throw "Ambiguous PowerShell working directory. Use -Project with an absolute path."
    }
}

$Scope = "global"
$Base = if ($env:USERPROFILE) { $env:USERPROFILE } else { $HOME }
$Target = ""
$TempCreated = $false
$Src = ""

$i = 0
while ($i -lt $args.Count) {
    $arg = $args[$i]
    switch -Regex ($arg) {
        '^(--here|-Here|-here)$' {
            Assert-ProjectLocation
            $Scope = "project"
            $Base = (Get-Location).Path
        }
        '^(--project|-Project|-project)$' {
            $Scope = "project"
            if ($i + 1 -ge $args.Count) {
                throw "--project needs a directory (e.g. -Project C:\tax-2026)."
            }
            $i++
            $projDir = $args[$i]
            if (-not [IO.Path]::IsPathRooted($projDir)) { Assert-ProjectLocation }
            $provider = $null
            $drive = $null
            $Base = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath(
                $projDir, [ref]$provider, [ref]$drive)
            if ($provider.Name -ne "FileSystem" -or -not [IO.Directory]::Exists($Base)) {
                throw "--project '$projDir' is not a directory."
            }
        }
        '^(-h|--help|-Help)$' {
            Show-Usage
            exit 0
        }
        '^(claude|codex|gemini|all)$' {
            $Target = $arg
        }
        default {
            Show-Usage
            throw "Unknown argument '$arg'."
        }
    }
    $i++
}

if (-not $Target) {
    $Target = "claude"
}

# Validate the interpreter before installing anything: a copy that cannot run
# the golden suite is not a usable install, and a broken Python must not leave
# a half-configured skill behind.
$Python = Get-PythonCommand
if (-not $Python) {
    Write-Host "  FAIL no Python 3.9+ interpreter found (tried python3, python, py -3)." -ForegroundColor Red
    Write-Warning "Install Python 3.9+ from https://www.python.org/downloads/ and rerun."
    exit 1
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
if (-not $scriptDir) {
    $scriptDir = (Get-Location).Path
}

$localSkillPath = Join-Path $scriptDir "skills\$Skill\SKILL.md"
if (Test-Path -LiteralPath $localSkillPath) {
    $Src = $scriptDir
    Write-Host "Installing from local checkout: $Src"
} elseif ($env:ITR_WALA_NO_FETCH -eq "1") {
    throw "ITR_WALA_NO_FETCH=1. Clone the repo and run .\install.ps1 from the checkout."
} else {
    $tempGuid = [guid]::NewGuid().ToString("N")
    $Src = Join-Path ([System.IO.Path]::GetTempPath()) "itr-wala-$tempGuid"
    New-Item -ItemType Directory -Path $Src -Force | Out-Null
    $TempCreated = $true

    $fetchRef = if ($Ref) { $Ref } else { "HEAD" }
    Write-Host "Fetching $Repo $(if ($Ref) { "@ $Ref" }) ..."

    $previousPrompt = $env:GIT_TERMINAL_PROMPT
    $env:GIT_TERMINAL_PROMPT = "0"
    try {
        git init --quiet $Src
        if ($LASTEXITCODE -ne 0) { throw "git init failed" }
        git -C $Src remote add origin $Repo
        if ($LASTEXITCODE -ne 0) { throw "git remote add failed" }
        git -C $Src fetch --depth 1 --quiet origin $fetchRef
        if ($LASTEXITCODE -ne 0) { throw "git fetch failed" }
        git -C $Src checkout --quiet FETCH_HEAD
        if ($LASTEXITCODE -ne 0) { throw "git checkout failed" }

        $fetchedCommit = (git -C $Src rev-parse HEAD).Trim()
        Write-Host "  fetched commit $fetchedCommit"
    } catch {
        if ($TempCreated -and (Test-Path -LiteralPath $Src)) {
            Remove-Item -LiteralPath $Src -Recurse -Force -ErrorAction SilentlyContinue
        }
        throw "Could not fetch $fetchRef from $Repo. $($_.Exception.Message)"
    } finally {
        $env:GIT_TERMINAL_PROMPT = $previousPrompt
    }
}

function Test-InstalledEngine([string]$Path) {
    $runArgs = @($Python.Args) + @("-B", (Join-Path $Path "scripts\test_tax_engine.py"))
    # PowerShell 5.1 can treat unittest's stderr output as a terminating error.
    $ErrorActionPreference = "Continue"
    & $Python.File @runArgs
    if ($LASTEXITCODE -ne 0) { throw "Verification failed for $Path." }
}

function Install-Into {
    param([string]$DestDir)

    # A file where a skills directory belongs is somebody else's data. Refuse
    # to delete it: only a directory (or nothing) is safe to install over.
    if (Test-Path -LiteralPath $DestDir -PathType Leaf) {
        throw "ERROR: '$DestDir' exists and is a file, not a skills directory. Move it aside and rerun."
    }
    if (-not (Test-Path -LiteralPath $DestDir)) {
        New-Item -ItemType Directory -Path $DestDir -Force | Out-Null
    }

    $DestDir = (Resolve-Path -LiteralPath $DestDir).ProviderPath
    $targetPath = Join-Path $DestDir $Skill
    if (Test-Path -LiteralPath $targetPath -PathType Leaf) {
        throw "ERROR: '$targetPath' exists and is a file, not an installed skill directory. Move it aside and rerun."
    }
    $srcSkillPath = Join-Path $Src "skills\$Skill"
    # Resolve junctions and symlinked parents, including .agents/skills in the checkout.
    $checkPaths = "from pathlib import Path; import sys; s, d = (Path(p).resolve() for p in sys.argv[1:]); print('same' if s == d else 'overlap' if s in d.parents or d in s.parents else 'separate')"
    $pathArgs = @($Python.Args) + @("-c", $checkPaths, $srcSkillPath, $targetPath)
    $relation = & $Python.File @pathArgs
    if ($LASTEXITCODE -ne 0) { throw "Could not resolve installation paths." }
    if ($relation -eq "same") {
        Test-InstalledEngine $srcSkillPath
        Write-Host "  already available from checkout -> $targetPath"
        return
    }
    if ($relation -ne "separate") { throw "Installation would overlap the skill source." }
    $item = Get-Item -LiteralPath $targetPath -Force -ErrorAction SilentlyContinue
    if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "'$targetPath' is a link. Move it aside and rerun."
    }
    if ($item -and (Get-ChildItem -LiteralPath $targetPath -Force | Select-Object -First 1)) {
        if (-not [IO.File]::Exists((Join-Path $targetPath "SKILL.md")) -or
            -not [IO.File]::Exists((Join-Path $targetPath "scripts/tax_engine.py"))) {
            throw "'$targetPath' contains files from an unrecognized installation. Move it aside and rerun."
        }
    }

    $stage = Join-Path $DestDir (".itr-wala-" + [guid]::NewGuid().ToString("N"))
    $new = Join-Path $stage "new"
    $previous = Join-Path $stage "previous"
    [IO.Directory]::CreateDirectory($stage) | Out-Null
    try {
        Copy-Item -LiteralPath $srcSkillPath -Destination $new -Recurse -Force
        Get-ChildItem -LiteralPath $new -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
        Get-ChildItem -LiteralPath $new -Recurse -File -Filter "*.pyc" | Remove-Item -Force
        Test-InstalledEngine $new
        if ($item) { [IO.Directory]::Move($targetPath, $previous) }
        try {
            [IO.Directory]::Move($new, $targetPath)
        } catch {
            if ([IO.Directory]::Exists($previous)) {
                try { [IO.Directory]::Move($previous, $targetPath) }
                catch { throw "Rollback failed. The previous installation is at $previous." }
            }
            throw
        }
        if ([IO.Directory]::Exists($previous)) {
            # Python 3.9+ leaves directory junctions inside the old copy alone.
            $removeArgs = @($Python.Args) + @("-c", "import shutil, sys; shutil.rmtree(sys.argv[1])", $previous)
            try { & $Python.File @removeArgs } catch { Write-Warning $_ }
            if ([IO.Directory]::Exists($previous)) {
                Write-Warning "Verified install is in place. Could not clean up $previous."
            }
        }
    } finally {
        # If rollback itself failed, leave the previous copy available for recovery.
        if (-not [IO.Directory]::Exists($previous)) {
            Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction Continue
        }
    }
    Write-Host "  OK   $targetPath"
}

function Install-CodexHome {
    if ($Scope -eq "global") {
        $codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $Base ".codex" }
        Install-Into (Join-Path $codexHome "skills")
    }
}

if ($Scope -eq "project") {
    Write-Host "Scope: project-local -> $Base"
    if ($Base -eq $Src) {
        Write-Warning "  NOTE: that is this repo - you are installing the skill into its own"
        Write-Warning "        source tree. You probably want the directory your tax documents"
        Write-Warning "        live in: .\install.ps1 -Project C:\your-tax-folder"
    }
} else {
    Write-Host "Scope: global -> $Base"
}

try {
    switch ($Target) {
        "claude" {
            Install-Into (Join-Path $Base ".claude\skills")
        }
        "codex" {
            Install-Into (Join-Path $Base ".agents\skills")
            Install-CodexHome
        }
        "gemini" {
            Install-Into (Join-Path $Base ".gemini\skills")
        }
        "all" {
            Install-Into (Join-Path $Base ".claude\skills")
            Install-Into (Join-Path $Base ".agents\skills")
            Install-CodexHome
            Install-Into (Join-Path $Base ".gemini\skills")
        }
    }
} catch {
    Write-Host "ERROR: installation failed: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if ($TempCreated -and (Test-Path -LiteralPath $Src)) {
        Remove-Item -LiteralPath $Src -Recurse -Force -ErrorAction SilentlyContinue
    }
}

Write-Host ""
if ($Scope -eq "project") {
    Write-Host "Done. The skill is local to $Base - start your CLI from"
    Write-Host "that directory (or below it) and only that project sees it."
    Write-Host "Your tax documents still need to stay out of version control; the skill"
    Write-Host "writes a workspace .gitignore when you begin a filing."
} else {
    Write-Host "Done. Restart your CLI, then say: `"file my ITR`" (Claude: /itr-wala, Codex: `$itr-wala)"
}

exit 0
