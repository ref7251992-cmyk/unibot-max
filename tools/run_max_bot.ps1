param(
    [int]$LocalPort = 8001
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Split-Path -Parent $scriptDir
$activatePath = Join-Path $projectRoot ".venv\Scripts\Activate.ps1"
$tunnelScriptPath = Join-Path $scriptDir "start_max_tunnel.ps1"
$runtimeLogDir = Join-Path $projectRoot "data\logs\runtime"

if (-not (Test-Path $activatePath)) {
    throw "Не найдено виртуальное окружение (.venv). Сначала создай и установи зависимости."
}

if (-not (Test-Path $tunnelScriptPath)) {
    throw "Не найден скрипт автотуннеля: $tunnelScriptPath"
}

if (-not (Test-Path $runtimeLogDir)) {
    New-Item -Path $runtimeLogDir -ItemType Directory | Out-Null
}

$appOutLogPath = Join-Path $runtimeLogDir "max_app_supervised.out.log"
$appErrLogPath = Join-Path $runtimeLogDir "max_app_supervised.err.log"
$tunnelOutLogPath = Join-Path $runtimeLogDir "max_tunnel_supervised.out.log"
$tunnelErrLogPath = Join-Path $runtimeLogDir "max_tunnel_supervised.err.log"

function Stop-ListenerOnPort {
    param([int]$Port)

    $connection = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($null -ne $connection) {
        Stop-Process -Id $connection.OwningProcess -Force -ErrorAction SilentlyContinue
        Start-Sleep -Seconds 1
    }
}

function Start-AppProcess {
    param(
        [string]$ProjectRoot,
        [string]$ActivateScriptPath,
        [string]$OutLogPath,
        [string]$ErrLogPath,
        [int]$Port
    )

    Stop-ListenerOnPort -Port $Port

    $command = ". '$ActivateScriptPath'; python -m src --port $Port"
    return Start-Process `
        -FilePath "powershell.exe" `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", $command) `
        -WindowStyle Hidden `
        -WorkingDirectory $ProjectRoot `
        -RedirectStandardOutput $OutLogPath `
        -RedirectStandardError $ErrLogPath `
        -PassThru
}

function Start-TunnelProcess {
    param(
        [string]$ProjectRoot,
        [string]$TunnelScriptPath,
        [string]$OutLogPath,
        [string]$ErrLogPath,
        [int]$Port
    )

    $command = "& '$TunnelScriptPath' -LocalPort $Port"
    return Start-Process `
        -FilePath "powershell.exe" `
        -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", $command) `
        -WindowStyle Hidden `
        -WorkingDirectory $ProjectRoot `
        -RedirectStandardOutput $OutLogPath `
        -RedirectStandardError $ErrLogPath `
        -PassThru
}

$appProcess = $null
$tunnelProcess = $null

try {
    Write-Host "Автозапуск MAX-бота активирован. Остановка: Ctrl+C." -ForegroundColor Green
    Write-Host "Логи приложения: $appOutLogPath (stdout), $appErrLogPath (stderr)"
    Write-Host "Логи туннеля: $tunnelOutLogPath (stdout), $tunnelErrLogPath (stderr)"

    $appProcess = Start-AppProcess `
        -ProjectRoot $projectRoot `
        -ActivateScriptPath $activatePath `
        -OutLogPath $appOutLogPath `
        -ErrLogPath $appErrLogPath `
        -Port $LocalPort

    $tunnelProcess = Start-TunnelProcess `
        -ProjectRoot $projectRoot `
        -TunnelScriptPath $tunnelScriptPath `
        -OutLogPath $tunnelOutLogPath `
        -ErrLogPath $tunnelErrLogPath `
        -Port $LocalPort

    while ($true) {
        Start-Sleep -Seconds 3

        if ($appProcess.HasExited) {
            Write-Warning "Процесс приложения завершился. Перезапуск..."
            $appProcess = Start-AppProcess `
                -ProjectRoot $projectRoot `
                -ActivateScriptPath $activatePath `
                -OutLogPath $appOutLogPath `
                -ErrLogPath $appErrLogPath `
                -Port $LocalPort
        }

        if ($tunnelProcess.HasExited) {
            Write-Warning "Процесс туннеля завершился. Перезапуск..."
            $tunnelProcess = Start-TunnelProcess `
                -ProjectRoot $projectRoot `
                -TunnelScriptPath $tunnelScriptPath `
                -OutLogPath $tunnelOutLogPath `
                -ErrLogPath $tunnelErrLogPath `
                -Port $LocalPort
        }
    }
}
finally {
    if ($null -ne $appProcess -and -not $appProcess.HasExited) {
        Stop-Process -Id $appProcess.Id -Force -ErrorAction SilentlyContinue
    }
    if ($null -ne $tunnelProcess -and -not $tunnelProcess.HasExited) {
        Stop-Process -Id $tunnelProcess.Id -Force -ErrorAction SilentlyContinue
    }
}
