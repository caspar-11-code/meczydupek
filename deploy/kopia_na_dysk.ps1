# Maly zestaw do odtworzenia bota na drugim dysku: program i ustawienia w jednym pliku ZIP (ponizej 1 MB) i JAK_ODTWORZYC.txt.
# Nie ma w nim tokenow (.env), bazy bota, dokumentow ani modeli AI. PowerShell, w katalogu bota:
#   powershell -ExecutionPolicy Bypass -File deploy\kopia_na_dysk.ps1 -Cel D:\Meczydupek_kopia
# Gdy nic sie nie zmienilo, ZIP zostaje ten sam. Obok lezy jeszcze poprzedni; innych plikow na tamtym dysku skrypt nie rusza.
# -Codziennie (PowerShell administratora): to samo codziennie o 04:00, zadaniem w Harmonogramie zadan. Wylaczenie: samo -Usun.
# -Auto (tak uruchamia go zadanie): tylko gdy folder kopii juz jest, zeby nie pisac na obcym dysku pod ta sama litera.
param([string]$Cel, [switch]$Codziennie, [switch]$Usun, [switch]$Auto)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$katalog = (Get-Item -LiteralPath (Split-Path $PSScriptRoot)).FullName
$zadanie = 'Meczydupek - kopia na drugi dysk'
$sha = [Security.Cryptography.SHA256]::Create()

# Lista dozwolonych, nie zabronionych: nowy plik z haslem albo z danymi sam tu nie trafi.
function Get-Pliki {
    foreach ($f in 'app', 'deploy', 'docs', 'scripts', 'tools') {
        Get-ChildItem -LiteralPath (Join-Path $katalog $f) -Recurse -File -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -notmatch '__pycache__' -and $_.Name -notlike '.env*' }
    }
    Get-ChildItem (Join-Path $katalog '*') -File -Force -Include 'Dockerfile', '.dockerignore', '.env.example', 'docker-compose*.yml',
        'requirements*.txt', '*.bat', '*START_STOP*.txt', 'README*.md', 'RUNBOOK*.md'
    foreach ($f in 'config/config.yaml', 'config/config.example.yaml', 'config/panel.env', 'data/plan_seed.json', 'data/jira_map.json') {
        Get-Item -LiteralPath (Join-Path $katalog $f) -ErrorAction SilentlyContinue
    }
}

function Get-Suma([IO.Stream]$dane) { try { [BitConverter]::ToString($sha.ComputeHash($dane)) } finally { $dane.Dispose() } }

# Nazwa i suma kontrolna kazdego pliku w ZIP: do porownania z plikami bota i do sprawdzenia, czy zapis sie udal.
function Get-Spis([string]$plik) {
    $z = [IO.Compression.ZipFile]::OpenRead($plik)
    try { ($z.Entries | ForEach-Object { "$($_.FullName) $(Get-Suma $_.Open())" }) -join "`n" } finally { $z.Dispose() }
}

try {
    if ($Usun) {
        if (Get-ScheduledTask -TaskName $zadanie -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $zadanie -Confirm:$false }
        '  Codzienna kopia wylaczona. Zestaw na drugim dysku zostaje.'
        exit 0
    }
    $Cel = "$Cel".TrimEnd('\', '/')
    if (-not $Cel -or -not [IO.Path]::IsPathRooted($Cel) -or $Cel -eq [IO.Path]::GetPathRoot($Cel).TrimEnd('\', '/')) {
        throw 'Podaj folder na drugim dysku, np. -Cel D:\Meczydupek_kopia'
    }
    $dysk = [IO.Path]::GetPathRoot($Cel)
    if (-not (Test-Path -LiteralPath $dysk)) { throw "Nie widze dysku $dysk Podlacz go i uruchom jeszcze raz." }
    if ($Auto -and -not (Test-Path -LiteralPath $Cel)) { throw "Na dysku $dysk nie ma folderu $Cel. To moze byc inny dysk, wiec nic nie zapisuje." }

    $pliki = [ordered]@{}  # nazwa w ZIP -> plik bota
    Get-Pliki | ForEach-Object { $_.FullName } | Sort-Object -Unique | ForEach-Object { $pliki[$_.Substring($katalog.Length + 1).Replace('\', '/')] = $_ }

    # Uszkodzony bot nie moze zastapic dobrej kopii, a token nie moze trafic na przenosny dysk.
    foreach ($n in 'Dockerfile', 'docker-compose.yml', 'app/main.py', 'config/config.yaml', 'data/plan_seed.json') {
        if (-not $pliki[$n] -or -not (Get-Item -LiteralPath $pliki[$n]).Length) { throw "W katalogu bota brakuje pliku $n albo jest pusty. Kopia zostaje bez zmian." }
    }
    if ([IO.File]::ReadAllText($pliki['config/config.yaml']) -notmatch '(?m)^people:') { throw 'Plik config/config.yaml wyglada na uszkodzony. Kopia zostaje bez zmian.' }
    foreach ($n in $pliki.Keys | Where-Object { $_ -match '^(config|data)/|^docker-compose|^\.env' }) {
        if ([IO.File]::ReadAllText($pliki[$n]) -cmatch '[MNO][A-Za-z\d_-]{23,28}\.[\w-]{6}\.[\w-]{27,}|AT[AS]TT3[\w=-]{20,}') {
            throw "W pliku $n jest cos, co wyglada na token. Tokeny maja byc tylko w .env. Kopia zostaje bez zmian."
        }
    }
    $spis = ($pliki.Keys | ForEach-Object { "$_ $(Get-Suma ([IO.File]::OpenRead($pliki[$_])))" }) -join "`n"

    if (-not (Test-Path -LiteralPath $Cel)) {
        New-Item -ItemType Directory -Path $Cel | Out-Null
        if ($env:OS -eq 'Windows_NT') {  # w srodku sa ustawienia zespolu: tylko to konto, administratorzy i system
            $ja = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
            & "$env:SystemRoot\System32\icacls.exe" $Cel /inheritance:r /grant:r "*${ja}:(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
            if ($LASTEXITCODE) { '  Uwaga: na tym dysku nie da sie ograniczyc dostepu do folderu, wiec zestaw otworzy kazdy, kto ma ten dysk.' }
        }
    }

    $zip = Join-Path $Cel 'Meczydupek_odtworzenie.zip'
    $stary = if (Test-Path -LiteralPath $zip) { try { Get-Spis $zip } catch { '' } }
    $zmiana = $stary -ne $spis
    if ($zmiana) {
        $nowy = "$zip.nowy"
        if (Test-Path -LiteralPath $nowy) { Remove-Item -LiteralPath $nowy }
        $z = [IO.Compression.ZipFile]::Open($nowy, 'Create')
        try { foreach ($n in $pliki.Keys) { [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($z, $pliki[$n], $n, 'Optimal') } } finally { $z.Dispose() }
        if ((Get-Spis $nowy) -ne $spis) { Remove-Item -LiteralPath $nowy; throw 'Zapisany plik rozni sie od oryginalu. Kopia zostaje bez zmian, sprawdz dysk.' }
        if ($stary) { Move-Item -LiteralPath $zip -Destination ($zip -replace '\.zip$', '_poprzednie.zip') -Force }
        Move-Item -LiteralPath $nowy -Destination $zip -Force
    }

    # Opis obok kopii: skad jest, jak jej uzyc i jakie dokumenty trzeba wgrac od nowa (same nazwy).
    $dokumenty = @(Get-ChildItem -LiteralPath (Join-Path $katalog 'dokumenty') -Recurse -File -ErrorAction SilentlyContinue | Sort-Object Name | ForEach-Object { "  $($_.Name)" })
    $opis = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'JAK_ODTWORZYC.txt'))
    $opis = $opis.Replace('{DATA}', (Get-Item -LiteralPath $zip).LastWriteTime.ToString('dd\/MM\/yyyy HH\:mm'))
    $opis = $opis.Replace('{WERSJA}', [regex]::Match([IO.File]::ReadAllText($pliki['docker-compose.yml']), 'meczydupek-bot:([\w.-]+)').Groups[1].Value)
    $opis = $opis.Replace('{ILE}', "$($dokumenty.Count)").Replace('{DOKUMENTY}', ($dokumenty -join "`n")) -replace "`r?`n", "`r`n"
    $txt = Join-Path $Cel 'JAK_ODTWORZYC.txt'
    if (-not (Test-Path -LiteralPath $txt) -or [IO.File]::ReadAllText($txt) -ne $opis) { [IO.File]::WriteAllText($txt, $opis, (New-Object Text.UTF8Encoding $true)) }

    "  $(if ($zmiana) { 'Zapisane' } else { 'Bez zmian' }): $zip ($($pliki.Count) plikow, $([math]::Ceiling((Get-Item -LiteralPath $zip).Length / 1KB)) kB)"

    if ($Codziennie) {
        $akcja = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" `
            -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Cel `"$Cel`" -Auto"
        Register-ScheduledTask -TaskName $zadanie -Action $akcja -Trigger (New-ScheduledTaskTrigger -Daily -At '04:00') `
            -Description "Program i ustawienia bota Meczydupek w jednym malym pliku na drugim dysku ($Cel). Wylaczenie: deploy\kopia_na_dysk.ps1 -Usun" `
            -Principal (New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType S4U -RunLevel Limited) `
            -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
                -ExecutionTimeLimit (New-TimeSpan -Minutes 10)) -Force | Out-Null
        "  Codziennie o 04:00: zadanie `"$zadanie`" w Harmonogramie zadan."
    }
    exit 0
} catch {
    '  ' + $_.Exception.Message
    exit 1
}
