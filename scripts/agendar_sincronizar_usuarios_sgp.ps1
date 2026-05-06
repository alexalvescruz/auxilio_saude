[CmdletBinding()]
param(
    [string]$TaskName = "AuxilioSaude - Sincronizar Usuarios SGP",
    [ValidateRange(1, 1440)]
    [int]$EveryMinutes = 15
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$cmdPath = Join-Path $scriptDir "sincronizar_usuarios_sgp_agendado.cmd"
$runnerPath = Join-Path $scriptDir "run_hidden.vbs"

if (-not (Test-Path $cmdPath)) {
    throw "Arquivo nao encontrado: $cmdPath"
}
if (-not (Test-Path $runnerPath)) {
    throw "Arquivo nao encontrado: $runnerPath"
}

$startAt = (Get-Date).AddMinutes(1)
$wscriptExecutable = Join-Path $env:SystemRoot "System32\wscript.exe"
$actionArguments = "//B //NoLogo `"$runnerPath`" `"$cmdPath`""
$action = New-ScheduledTaskAction `
    -Execute $wscriptExecutable `
    -Argument $actionArguments
$trigger = New-ScheduledTaskTrigger `
    -Once `
    -At $startAt `
    -RepetitionInterval (New-TimeSpan -Minutes $EveryMinutes) `
    -RepetitionDuration ([TimeSpan]::FromDays(9999))
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -Hidden

$description = "Executa a sincronizacao automatizada dos usuarios SGP."
$registeredAs = $null

function Remove-ExistingTask {
    param(
        [string]$Name
    )

    if (Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $Name -Confirm:$false | Out-Null
    }
}

try {
    $principal = New-ScheduledTaskPrincipal `
        -UserId "SYSTEM" `
        -LogonType ServiceAccount `
        -RunLevel Highest

    Remove-ExistingTask -Name $TaskName

    Register-ScheduledTask `
        -TaskName $TaskName `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal `
        -Description $description `
        -ErrorAction Stop `
        -Force | Out-Null

    $registeredAs = "SYSTEM"
} catch {
    Remove-ExistingTask -Name $TaskName

    $currentUser = "$env:USERDOMAIN\$env:USERNAME"

    try {
        $principal = New-ScheduledTaskPrincipal `
            -UserId $currentUser `
            -LogonType S4U `
            -RunLevel Limited

        Register-ScheduledTask `
            -TaskName $TaskName `
            -Action $action `
            -Trigger $trigger `
            -Settings $settings `
            -Principal $principal `
            -Description $description `
            -ErrorAction Stop `
            -Force | Out-Null

        $registeredAs = "$currentUser (S4U)"
        Write-Warning "Nao foi possivel registrar a tarefa como SYSTEM nesta sessao. A tarefa foi atualizada para o usuario atual em modo nao interativo (S4U)."
    } catch {
        Remove-ExistingTask -Name $TaskName

        $principal = New-ScheduledTaskPrincipal `
            -UserId $currentUser `
            -LogonType Interactive `
            -RunLevel Limited

        Register-ScheduledTask `
            -TaskName $TaskName `
            -Action $action `
            -Trigger $trigger `
            -Settings $settings `
            -Principal $principal `
            -Description $description `
            -ErrorAction Stop `
            -Force | Out-Null

        $registeredAs = $currentUser
        Write-Warning "Nao foi possivel registrar a tarefa como SYSTEM/S4U nesta sessao. A tarefa foi atualizada para o usuario atual em modo interativo."
    }
}

Write-Host "Tarefa agendada criada/atualizada com sucesso."
Write-Host "Nome: $TaskName"
Write-Host "Intervalo: a cada $EveryMinutes minuto(s)"
Write-Host "Comando: wscript.exe (oculto) -> cmd.exe /c `"$cmdPath`""
Write-Host "Executando como: $registeredAs"
Write-Host "Inicio aproximado: $($startAt.ToString("dd/MM/yyyy HH:mm:ss"))"
Write-Host ""
Write-Host "Importante: o comando respeita o horario configurado em Parametros do Sistema -> App Usuarios."
Write-Host ""
Write-Host "Para remover a tarefa depois, use:"
Write-Host "schtasks /Delete /TN `"$TaskName`" /F"
