# Configure Clerk (dev instance) for the Quorum Vercel production URL.
# Usage: .\scripts\clerk-setup-vercel-domain.ps1
# Requires CLERK_SECRET_KEY in frontend/.env.local or the environment.

$ErrorActionPreference = "Stop"

$FrontendDir = Join-Path $PSScriptRoot ".." "frontend"
$EnvFile = Join-Path $FrontendDir ".env.local"
$ProductionUrl = "https://quorum-girish-hiremaths-projects.vercel.app"
$LegacyUrl = "https://new-code-fin-agent-girish-hiremaths-projects.vercel.app"
$LocalUrl = "http://localhost:3000"

function Get-ClerkSecretKey {
    if ($env:CLERK_SECRET_KEY) {
        return $env:CLERK_SECRET_KEY.Trim()
    }
    if (-not (Test-Path $EnvFile)) {
        throw "Missing CLERK_SECRET_KEY and frontend/.env.local"
    }
    $line = Get-Content $EnvFile | Where-Object { $_ -match '^CLERK_SECRET_KEY=' } | Select-Object -First 1
    if (-not $line) {
        throw "CLERK_SECRET_KEY not found in frontend/.env.local"
    }
    return ($line -replace '^CLERK_SECRET_KEY="', '' -replace '"$', '')
        .Replace('\r\n', '')
        .Trim()
}

function Get-ClerkExe {
    $candidates = @(
        "$env:APPDATA\npm\clerk.cmd",
        "C:\home\gengirish\.npm-global\node_modules\clerk\node_modules\@clerk\cli-win32-x64\bin\clerk.exe"
    )
    foreach ($path in $candidates) {
        if (Test-Path $path) {
            return $path
        }
    }
    throw "Clerk CLI not found. Run: npm install -g clerk"
}

$key = Get-ClerkSecretKey
$clerk = Get-ClerkExe
$patchFile = Join-Path $env:TEMP "quorum-clerk-domain-patch.json"
@{
    development_origin = $ProductionUrl
    allowed_origins    = @($ProductionUrl, $LegacyUrl, $LocalUrl)
} | ConvertTo-Json -Compress | Set-Content -NoNewline $patchFile

Write-Host "Patching Clerk instance for $ProductionUrl ..."
& $clerk api /instance -X PATCH --file $patchFile --secret-key $key --yes
if ($LASTEXITCODE -ne 0) {
    throw "clerk api PATCH failed (exit $LASTEXITCODE)"
}

Remove-Item $patchFile -ErrorAction SilentlyContinue
Write-Host "Done. Verify sign-in at $ProductionUrl/sign-in"
