# Panel administratora pod zwyklym linkiem w sieci ZeroTier, bez tunelu i bez hasla serwera (logowanie do panelu zostaje).
# Panel dalej slucha tylko na 127.0.0.1:8780. Windows przyjmuje polaczenia wylacznie na adresie ZeroTier tego serwera
# i podaje je panelowi, a zapora wpuszcza tylko wymienione komputery. Na pozostalych adresach serwera nic nie slucha.
#
# PowerShell administratora na serwerze (adresy pokazuje program ZeroTier na kazdym komputerze):
#   powershell -ExecutionPolicy Bypass -File C:\meczydupek_EXE\deploy\panel_zerotier.ps1 -Adres ADRES_SERWERA -Komputery ADRES_1,ADRES_2
# Kolejne uruchomienie zastepuje liste komputerow. Cofniecie wszystkiego: ta sama komenda z samym -Usun.
param([string]$Adres, [string]$Komputery, [switch]$Usun)
$ErrorActionPreference = 'Stop'
$nazwa = 'Meczydupek - panel przez ZeroTier'
$port = 8780
$plik = Join-Path (Split-Path $PSScriptRoot) 'config\panel.env'
$netsh = "$env:SystemRoot\System32\netsh.exe"

$ja = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $ja.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Uruchom to w PowerShellu administratora.' }

if (-not $Usun) {
    $karta = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -eq $Adres }
    if (-not $karta -or $karta.InterfaceAlias -notlike 'ZeroTier*') { throw "Adres '$Adres' nie nalezy do karty ZeroTier na tym serwerze." }
    $lista = @($Komputery -split '[,; ]+' | Where-Object { $_ })
    if (-not $lista) { throw 'Podaj co najmniej jeden komputer, ktory ma miec dostep (-Komputery).' }
    foreach ($k in $lista) { if ($k -notmatch '^((25[0-5]|2[0-4]\d|1?\d?\d)(\.(?!$)|$)){4}$') { throw "To nie jest adres pojedynczego komputera: $k" } }
}

# Sprzatniecie poprzedniego ustawienia (tylko tego, co zrobil ten skrypt).
foreach ($r in @(Get-NetFirewallRule -DisplayName $nazwa -ErrorAction SilentlyContinue)) {
    $stary = ($r | Get-NetFirewallAddressFilter).LocalAddress
    & $netsh interface portproxy delete v4tov4 listenaddress=$stary listenport=$port | Out-Null
    $r | Remove-NetFirewallRule
}
if (Get-ScheduledTask -TaskName $nazwa -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $nazwa -Confirm:$false }
if ($Usun) {
    if (Test-Path $plik) { Remove-Item $plik }
    "Cofniete. Panel jest znowu dostepny tylko na serwerze (http://localhost:$port) i przez tunel SSH."
    exit 0
}

New-NetFirewallRule -DisplayName $nazwa -Description 'Panel administratora bota Meczydupek: tylko wymienione komputery z sieci ZeroTier.' `
    -Direction Inbound -Action Allow -Protocol TCP -LocalAddress $Adres -LocalPort $port -RemoteAddress $lista `
    -Program "$env:SystemRoot\System32\svchost.exe" -Service iphlpsvc | Out-Null

# Karta ZeroTier pojawia sie dopiero po starcie systemu, a przekierowanie na adres, ktorego jeszcze nie ma, nie dziala.
# Zadanie po starcie i po kazdym polaczeniu z siecia sprawdza przekierowanie i w razie potrzeby zaklada je od nowa.
# Polecenie jest wpisane w zadanie (a nie w plik), bo katalog bota moze zmieniac kazdy uzytkownik serwera.
$polecenie = "`$a='$Adres';`$p=$port;for(`$i=0;`$i -lt 150 -and -not(Get-NetIPAddress -IPAddress `$a -AddressState Preferred -EA 0);`$i++){Start-Sleep 2};" +
    "`$t=New-Object Net.Sockets.TcpClient;try{`$ok=`$t.ConnectAsync(`$a,`$p).Wait(3000)}catch{`$ok=`$false};`$t.Close();" +
    "if(-not `$ok){`$n=`$env:SystemRoot+'\System32\netsh.exe';& `$n interface portproxy delete v4tov4 listenaddress=`$a listenport=`$p;" +
    "& `$n interface portproxy add v4tov4 listenaddress=`$a listenport=`$p connectaddress=127.0.0.1 connectport=`$p}"
$akcja = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
    -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -Command `"$polecenie`""
$siec = New-CimInstance -ClientOnly -CimClass (Get-CimClass -Namespace Root/Microsoft/Windows/TaskScheduler -ClassName MSFT_TaskEventTrigger)
$siec.Enabled = $true
$siec.Subscription = '<QueryList><Query Id="0" Path="Microsoft-Windows-NetworkProfile/Operational"><Select ' +
    'Path="Microsoft-Windows-NetworkProfile/Operational">*[System[(EventID=10000)]]</Select></Query></QueryList>'
Register-ScheduledTask -TaskName $nazwa -Action $akcja -Trigger (New-ScheduledTaskTrigger -AtStartup), $siec `
    -Description 'Panel administratora bota Meczydupek pod adresem ZeroTier. Cofniecie: deploy\panel_zerotier.ps1 -Usun' `
    -Principal (New-ScheduledTaskPrincipal -UserId 'SYSTEM') `
    -Settings (New-ScheduledTaskSettingsSet -MultipleInstances Queue -ExecutionTimeLimit (New-TimeSpan -Minutes 10) `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable) | Out-Null
Start-ScheduledTask -TaskName $nazwa

[IO.File]::WriteAllText($plik, "MDK_PANEL_HOSTS=$Adres`n")
"Gotowe: http://${Adres}:$port, tylko dla: $($lista -join ', ')"
"Zeby panel przyjmowal ten adres, w systemie bota: docker compose --profile panel up -d panel"
