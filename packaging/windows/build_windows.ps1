param(
    [switch]$SkipTests,
    [switch]$SkipPipUpgrade,
    [string]$PythonExePath = "",
    [string]$PipIndexUrl = "",
    [string[]]$TrustedHost = @(),
    [string]$Wheelhouse = "",
    [switch]$Offline
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Resolve-Path (Join-Path $ScriptDir "..\..")
$VenvDir = Join-Path $RepoRoot ".venv-windows-build"
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"
$ReleaseDir = Join-Path $RepoRoot "release"
$ZipPath = Join-Path $ReleaseDir "SubmissionAssistant-windows-portable.zip"
$DistRoot = Join-Path $RepoRoot "dist\windows"
$DistApp = Join-Path $DistRoot "SubmissionAssistant"
$SpecPath = Join-Path $ScriptDir "SubmissionAssistant.spec"

function Get-PythonVersion {
    param([string]$Executable)
    if (-not (Test-Path $Executable)) {
        return $null
    }
    $versionText = & $Executable -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
    if ($LASTEXITCODE -ne 0) {
        return $null
    }
    return $versionText.Trim()
}

function Test-PythonVersionAtLeast311 {
    param([string]$VersionText)
    if ([string]::IsNullOrWhiteSpace($VersionText)) {
        return $false
    }
    $parts = $VersionText.Trim().Split(".")
    if ($parts.Count -lt 2) {
        return $false
    }
    $major = [int]$parts[0]
    $minor = [int]$parts[1]
    return ($major -gt 3 -or ($major -eq 3 -and $minor -ge 11))
}

function Test-CandidatePython {
    param(
        [string]$Command,
        [string[]]$PrefixArguments = @()
    )
    try {
        $versionText = & $Command @PrefixArguments -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
        if ($LASTEXITCODE -ne 0) {
            return $false
        }
        return Test-PythonVersionAtLeast311 -VersionText $versionText
    } catch {
        return $false
    }
}

function New-VenvWithCandidate {
    param(
        [string]$Command,
        [string[]]$PrefixArguments = @()
    )
    & $Command @PrefixArguments -m venv $VenvDir
    return ($LASTEXITCODE -eq 0 -and (Test-Path $PythonExe))
}

function New-BuildVenv {
    Write-Host "Creating build virtual environment..."

    if (-not [string]::IsNullOrWhiteSpace($PythonExePath)) {
        if (-not (Test-CandidatePython -Command $PythonExePath)) {
            throw "The supplied -PythonExePath is not Python 3.11+: $PythonExePath"
        }
        if (New-VenvWithCandidate -Command $PythonExePath) {
            return
        }
        throw "Failed to create venv with -PythonExePath: $PythonExePath"
    }

    $candidates = @()

    if (Get-Command py -ErrorAction SilentlyContinue) {
        try {
            & py -0p | Out-Null
            if ($LASTEXITCODE -eq 0) {
                $candidates += @{ Command = "py"; Args = @("-3.12") }
                $candidates += @{ Command = "py"; Args = @("-3.11") }
            } else {
                Write-Host "The 'py' command is not the Windows Python Launcher on this machine; skipping py -3.11." -ForegroundColor Yellow
            }
        } catch {
            Write-Host "The 'py' command is not the Windows Python Launcher on this machine; skipping py -3.11." -ForegroundColor Yellow
        }
    }

    foreach ($commandName in @("python", "python3")) {
        if (Get-Command $commandName -ErrorAction SilentlyContinue) {
            $candidates += @{ Command = $commandName; Args = @() }
        }
    }

    foreach ($path in @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
        "$env:ProgramFiles\Python312\python.exe",
        "$env:ProgramFiles\Python311\python.exe",
        "${env:ProgramFiles(x86)}\Python312-32\python.exe",
        "${env:ProgramFiles(x86)}\Python311-32\python.exe"
    )) {
        if (-not [string]::IsNullOrWhiteSpace($path) -and (Test-Path $path)) {
            $candidates += @{ Command = $path; Args = @() }
        }
    }

    foreach ($candidate in $candidates) {
        if (Test-CandidatePython -Command $candidate.Command -PrefixArguments $candidate.Args) {
            Write-Host "Using Python candidate: $($candidate.Command) $($candidate.Args -join ' ')"
            if (New-VenvWithCandidate -Command $candidate.Command -PrefixArguments $candidate.Args) {
                return
            }
        }
    }

    throw "Could not find Python 3.11+. Install Python 3.11+ 64-bit, or rerun with -PythonExePath C:\Path\To\Python311\python.exe"
}

function Invoke-RepoPython {
    param([string[]]$Arguments)
    & $PythonExe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "python command failed: $($Arguments -join ' ')"
    }
}

function Get-HostFromUrl {
    param([string]$Url)
    if ([string]::IsNullOrWhiteSpace($Url)) {
        return ""
    }
    try {
        return ([System.Uri]$Url).Host
    } catch {
        return ""
    }
}

function Invoke-PipInstall {
    param([string[]]$InstallArguments)

    $pipArguments = @(
        "-m", "pip", "install",
        "--disable-pip-version-check",
        "--timeout", "60",
        "--retries", "10"
    )

    if ($Offline) {
        if ([string]::IsNullOrWhiteSpace($Wheelhouse)) {
            throw "Offline mode requires -Wheelhouse <path>."
        }
        $pipArguments += @("--no-index")
    } elseif (-not [string]::IsNullOrWhiteSpace($PipIndexUrl)) {
        $pipArguments += @("-i", $PipIndexUrl)
        $indexHost = Get-HostFromUrl -Url $PipIndexUrl
        if (-not [string]::IsNullOrWhiteSpace($indexHost) -and $TrustedHost -notcontains $indexHost) {
            $TrustedHost += $indexHost
        }
    }

    if (-not [string]::IsNullOrWhiteSpace($Wheelhouse)) {
        $pipArguments += @("--find-links", $Wheelhouse)
    }

    foreach ($hostName in $TrustedHost) {
        if (-not [string]::IsNullOrWhiteSpace($hostName)) {
            $pipArguments += @("--trusted-host", $hostName)
        }
    }

    $pipArguments += $InstallArguments
    Invoke-RepoPython -Arguments $pipArguments
}

function Assert-PythonVersion {
    $versionText = Get-PythonVersion -Executable $PythonExe
    if (-not (Test-PythonVersionAtLeast311 -VersionText $versionText)) {
        throw "Python 3.11+ is required for the Windows build. Current venv uses Python $versionText. Install Python 3.11+ and run: Remove-Item .venv-windows-build -Recurse -Force"
    }
}

Set-Location $RepoRoot

if (Test-Path $PythonExe) {
    $existingVersion = Get-PythonVersion -Executable $PythonExe
    if (-not (Test-PythonVersionAtLeast311 -VersionText $existingVersion)) {
        Write-Host "Existing build venv uses Python $existingVersion; removing it and recreating with Python 3.11+..."
        Remove-Item $VenvDir -Recurse -Force
    }
}

if (-not (Test-Path $PythonExe)) {
    New-BuildVenv
}

Assert-PythonVersion

Write-Host "Installing build dependencies..."
try {
    if (-not $SkipPipUpgrade) {
        Invoke-PipInstall -InstallArguments @("--upgrade", "pip")
    }
    Invoke-PipInstall -InstallArguments @("-r", "requirements-build.txt")
} catch {
    Write-Host ""
    Write-Host "Dependency installation failed." -ForegroundColor Red
    Write-Host "If this is an SSL or pypi.org connection problem, retry with a mirror, for example:" -ForegroundColor Yellow
    Write-Host "powershell -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1 -PipIndexUrl https://pypi.tuna.tsinghua.edu.cn/simple -TrustedHost pypi.tuna.tsinghua.edu.cn -SkipPipUpgrade" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "For an offline build, download wheels on a networked machine first:" -ForegroundColor Yellow
    Write-Host "py -3 -m pip download -r requirements-build.txt -d wheelhouse" -ForegroundColor Yellow
    Write-Host "Then copy the wheelhouse folder here and run:" -ForegroundColor Yellow
    Write-Host "powershell -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1 -Offline -Wheelhouse .\wheelhouse -SkipPipUpgrade" -ForegroundColor Yellow
    throw
}

if (-not $SkipTests) {
    Write-Host "Running tests..."
    Invoke-RepoPython -Arguments @("-m", "unittest", "discover", "-s", "tests", "-v")
}

Write-Host "Building Windows portable app..."
if (Test-Path $DistRoot) {
    Remove-Item $DistRoot -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $ReleaseDir | Out-Null
Invoke-RepoPython -Arguments @(
    "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--distpath", "dist\windows",
    "--workpath", "build\windows",
    $SpecPath
)

if (-not (Test-Path $DistApp)) {
    throw "Expected app folder not found: $DistApp"
}

Write-Host "Creating portable zip..."
if (Test-Path $ZipPath) {
    Remove-Item $ZipPath -Force
}
Compress-Archive -Path (Join-Path $DistApp "*") -DestinationPath $ZipPath -Force

Write-Host ""
Write-Host "Done."
Write-Host "Portable package: $ZipPath"
Write-Host "Usage: unzip, then double-click SubmissionAssistant.exe"
