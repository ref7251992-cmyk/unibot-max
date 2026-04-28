param(
    [int]$LocalPort = 8001,
    [string]$ApiBaseUrl = "https://platform-api.max.ru",
    [int]$StartupTimeoutSeconds = 60
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Get-MaxToken {
    param([string]$EnvPath)

    if (-not (Test-Path $EnvPath)) {
        throw ".env file not found: $EnvPath"
    }

    foreach ($line in (Get-Content -Path $EnvPath -Encoding UTF8)) {
        $trimmed = $line.Trim()
        if ($trimmed.StartsWith("MAX__TOKEN=")) {
            return $trimmed.Substring("MAX__TOKEN=".Length).Trim()
        }
    }

    return $null
}

function Wait-TunnelUrl {
    param(
        [System.Diagnostics.Process]$Process,
        [string]$OutLogPath,
        [string]$ErrLogPath,
        [int]$TimeoutSeconds
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if ($Process.HasExited) {
            return $null
        }

        foreach ($path in @($OutLogPath, $ErrLogPath)) {
            if (-not (Test-Path $path)) {
                continue
            }
            $content = Get-Content -Path $path -Raw -Encoding UTF8
            if ([string]::IsNullOrWhiteSpace($content)) {
                continue
            }
            $match = [regex]::Match($content, "your url is:\s*(https://[^\s]+)")
            if ($match.Success) {
                return $match.Groups[1].Value
            }
        }

        Start-Sleep -Milliseconds 500
    }

    return $null
}

function Invoke-MaxApiJson {
    param(
        [string]$Method,
        [string]$Uri,
        [string]$Token,
        [object]$Body = $null
    )

    $headers = @{
        Authorization = $Token
        "Content-Type" = "application/json"
    }

    if ($null -eq $Body) {
        return Invoke-RestMethod -Method $Method -Uri $Uri -Headers $headers -TimeoutSec 30
    }

    return Invoke-RestMethod `
        -Method $Method `
        -Uri $Uri `
        -Headers $headers `
        -Body ($Body | ConvertTo-Json -Depth 10) `
        -TimeoutSec 30
}

function Sync-Webhooks {
    param(
        [string]$ApiBase,
        [string]$Token,
        [string]$WebhookUrl
    )

    $subs = Invoke-MaxApiJson -Method "GET" -Uri "$ApiBase/subscriptions" -Token $Token
    if ($subs.subscriptions) {
        foreach ($sub in $subs.subscriptions) {
            if ($sub.url -eq $WebhookUrl) {
                continue
            }
            $encodedUrl = [uri]::EscapeDataString([string]$sub.url)
            Invoke-MaxApiJson `
                -Method "DELETE" `
                -Uri "$ApiBase/subscriptions?url=$encodedUrl" `
                -Token $Token | Out-Null
        }
    }

    Invoke-MaxApiJson `
        -Method "POST" `
        -Uri "$ApiBase/subscriptions" `
        -Token $Token `
        -Body @{ url = $WebhookUrl } | Out-Null
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Split-Path -Parent $scriptDir
$envPath = Join-Path $projectRoot ".env"
$token = Get-MaxToken -EnvPath $envPath

if ([string]::IsNullOrWhiteSpace($token)) {
    throw "MAX__TOKEN not found in .env."
}

$npx = Get-Command npx.cmd -ErrorAction SilentlyContinue
if ($null -eq $npx) {
    $npx = Get-Command npx -ErrorAction SilentlyContinue
}
if ($null -eq $npx) {
    throw "npx was not found. Install Node.js."
}

Write-Host "MAX webhook auto mode started. Press Ctrl+C to stop." -ForegroundColor Green

while ($true) {
    $logSuffix = [guid]::NewGuid().ToString("N")
    $outLogPath = Join-Path $scriptDir "localtunnel.$logSuffix.out.log"
    $errLogPath = Join-Path $scriptDir "localtunnel.$logSuffix.err.log"

    $proc = Start-Process `
        -FilePath $npx.Source `
        -ArgumentList @("--yes", "localtunnel", "--port", "$LocalPort") `
        -WorkingDirectory $projectRoot `
        -RedirectStandardOutput $outLogPath `
        -RedirectStandardError $errLogPath `
        -PassThru

    $publicUrl = Wait-TunnelUrl `
        -Process $proc `
        -OutLogPath $outLogPath `
        -ErrLogPath $errLogPath `
        -TimeoutSeconds $StartupTimeoutSeconds

    if ([string]::IsNullOrWhiteSpace($publicUrl)) {
        Write-Warning "Failed to get tunnel URL. Restarting in 3s."
        if (-not $proc.HasExited) {
            Stop-Process -Id $proc.Id -Force
        }
        Start-Sleep -Seconds 3
        continue
    }

    $webhookUrl = "$publicUrl/api/max/webhook"
    Sync-Webhooks -ApiBase $ApiBaseUrl -Token $token -WebhookUrl $webhookUrl
    Write-Host "Webhook active: $webhookUrl" -ForegroundColor Cyan

    Wait-Process -Id $proc.Id
    Write-Warning "Tunnel exited. Restarting in 3s."
    Start-Sleep -Seconds 3
}
