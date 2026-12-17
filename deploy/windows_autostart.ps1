# Rejestruje w Harmonogramie zadan zadanie "Meczydupek - autostart" (konto <konto-bota>, bez zapisywania hasla).
# Przy starcie systemu i co 5 minut uruchamia dystrybucje WSL "meczydupek" i utrzymuje ja wlaczona;
# w niej systemd uruchamia Dockera, a Docker kontenery bota (restart: unless-stopped).
# Rejestracja wymaga administratora (jedno okno UAC). Potem konto <konto-bota> moze zadanie wlaczac,
# wylaczac i uruchamiac bez administratora (pliki !!!_START / !!!_STOP w C:\meczydupek_EXE).
#   powershell -ExecutionPolicy Bypass -File C:\meczydupek_EXE\deploy\windows_autostart.ps1
param([string]$Konto = "$env:USERDOMAIN\$env:USERNAME")
$ErrorActionPreference = 'Stop'

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    $p = Start-Process powershell.exe -Verb RunAs -Wait -PassThru -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"", '-Konto', "`"$Konto`"")
    exit $p.ExitCode
}

$nazwa = 'Meczydupek - autostart'
$wsl = Join-Path $env:ProgramFiles 'WSL\wsl.exe'
if (-not (Test-Path $wsl)) { $wsl = Join-Path $env:SystemRoot 'System32\wsl.exe' }

$akcja = New-ScheduledTaskAction -Execute $wsl -Argument '-d meczydupek -u root --exec /bin/sleep infinity'
$przyStarcie = New-ScheduledTaskTrigger -AtStartup
$kontrola = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 5) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
$principal = New-ScheduledTaskPrincipal -UserId $Konto -LogonType S4U -RunLevel Limited
$ustawienia = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
$opis = 'Uruchamia system bota Meczydupek (WSL "meczydupek": Docker, bot, AI) przy starcie serwera i pilnuje, ' +
        'zeby dzialal. Zatrzymanie: C:\meczydupek_EXE\!!!_STOP_BOTA_MECZYDUPEK.bat'
Register-ScheduledTask -TaskName $nazwa -Description $opis -Action $akcja -Trigger $przyStarcie, $kontrola `
    -Principal $principal -Settings $ustawienia -Force | Out-Null

# Konto bota w Windows (<konto-bota>) moze zadanie wlaczac, wylaczac i uruchamiac bez administratora.
$sid = (New-Object Security.Principal.NTAccount($Konto)).Translate([Security.Principal.SecurityIdentifier]).Value
$serwis = New-Object -ComObject Schedule.Service
$serwis.Connect()
$zadanie = $serwis.GetFolder('\').GetTask($nazwa)
$sd = $zadanie.GetSecurityDescriptor(4)
$wpis = "(A;;FA;;;$sid)"
if ($sd -notmatch [regex]::Escape($wpis)) { $zadanie.SetSecurityDescriptor($sd + $wpis, 0) }
exit 0
