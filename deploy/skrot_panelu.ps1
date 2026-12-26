# Skrot do panelu administratora na pulpicie Windows. Sam znajduje port panelu i sprawdza, czy panel odpowiada.
# Administrator nie jest potrzebny. Na komputerze z botem skrot robi START, a recznie, w katalogu bota:
#   powershell -ExecutionPolicy Bypass -File deploy\skrot_panelu.ps1
# Na innym komputerze podaj adres, pod ktorym otwierasz panel:
#   powershell -ExecutionPolicy Bypass -File deploy\skrot_panelu.ps1 -Adres http://ADRES_SERWERA:8780
# -Auto (tak uruchamia go START): tylko gdy panel dziala, a skrotu jeszcze nie ma. W innym razie nic nie robi i nic nie pisze.
param([string]$Adres, [switch]$Auto, [int]$Czekaj = 10, [string]$Pulpit = [Environment]::GetFolderPath('Desktop'))
$ErrorActionPreference = 'Stop'
$katalog = Split-Path $PSScriptRoot

function Read-Tekst([string]$plik) {
    $sciezka = Join-Path $katalog $plik
    if (Test-Path -LiteralPath $sciezka) { [IO.File]::ReadAllText($sciezka) -replace "`r" } else { '' }
}

# Porty z ustawien uslugi "panel" w plikach Compose: najpierw zmiany na tym komputerze, potem domyslne.
function Get-Port {
    foreach ($plik in 'docker-compose.override.yml', 'docker-compose.yml') {
        $panel = [regex]::Match((Read-Tekst $plik), '(?ms)^  panel:[^\n]*\n(.*?)(?=^ {0,2}[^\s#]|\z)').Groups[1].Value -replace '(?m)(^|\s)#.*$'
        foreach ($wzor in '(?m)(?:^\s*-|[\[,])\s*["'']?(?:[\d.]+:|\[[\da-fA-F:]+\]:)?(\d{2,5}):\d{2,5}\b', '\bpublished:\s*["'']?(\d{2,5})',
                          '\bMDK_PANEL_PORT["'']?\s*[:=]\s*["'']?(\d{2,5})') {
            foreach ($trafienie in [regex]::Matches($panel, $wzor)) { [int]$trafienie.Groups[1].Value }
        }
    }
    8780
}

# Panel odpowiada na /zdrowie slowem "ok". Nic wiecej nie jest wysylane.
function Test-Panel([string]$url) {
    try {
        $pytanie = [Net.HttpWebRequest][Net.WebRequest]::Create(($url -replace '//localhost\b', '//127.0.0.1') + '/zdrowie')
        $pytanie.Proxy = $null; $pytanie.AllowAutoRedirect = $false; $pytanie.Timeout = 3000; $pytanie.ReadWriteTimeout = 3000
        $odpowiedz = $pytanie.GetResponse()
        try {
            $znaki = New-Object char[] 8
            $ile = (New-Object IO.StreamReader($odpowiedz.GetResponseStream())).Read($znaki, 0, 8)
            return (New-Object string($znaki, 0, $ile)).Trim() -eq 'ok'
        } finally { $odpowiedz.Close() }
    } catch { return $false }
}

# Jezyk i ikona jak u bota; bez config.yaml (inny komputer): jezyk Windows i domyslna ikona.
$config = Read-Tekst 'config/config.yaml'
$jezyk = if ($config -match '(?m)^language:\s*["'']?(pl|en)\b') { $Matches[1] } elseif ($config) { 'pl' } else { (Get-UICulture).TwoLetterISOLanguageName }
$wariant = if ($config -match '(?m)^icon:\s*["'']?([a-z]+)') { $Matches[1] } else { 'clock' }
function Get-Napis([string]$pl, [string]$en) { if ($jezyk -eq 'pl') { $pl } else { $en } }

try {
    if (-not $Pulpit -or -not (Test-Path -LiteralPath $Pulpit)) { throw (Get-Napis 'Nie widze pulpitu tego konta Windows.' 'Cannot find the desktop of this Windows account.') }
    $porty = @(Get-Port | Select-Object -Unique)
    if ($Adres) {
        $u = $null
        if ($Adres -notmatch '^\w+://') { $Adres = "http://$Adres" }
        if (-not [Uri]::TryCreate($Adres, [UriKind]::Absolute, [ref]$u) -or $u.Scheme -notin 'http', 'https' -or -not $u.Host -or $u.UserInfo) {
            throw (Get-Napis 'Podaj adres panelu, np. -Adres http://ADRES_SERWERA:8780' 'Give the address of the panel, e.g. -Adres http://SERVER_ADDRESS:8780')
        }
        $adresy = @($u.GetLeftPart([UriPartial]::Authority))
        if ($u.Scheme -eq 'http' -and $u.IsDefaultPort) { $adresy = @($porty | ForEach-Object { "http://$($u.Host):$_" }) + $adresy }
    } else { $adresy = @($porty | ForEach-Object { "http://localhost:$_" }) }

    if ($Auto) {
        $jest = '(?m)^URL=(?:' + (($adresy | ForEach-Object { [regex]::Escape($_) -replace 'localhost', '(?:localhost|127\.0\.0\.1)' }) -join '|') + ')/?\s*$'
        if (Get-ChildItem -LiteralPath $Pulpit -Filter *.url | Where-Object { [IO.File]::ReadAllText($_.FullName) -match $jest }) { exit 0 }
    }

    $koniec = (Get-Date).AddSeconds($Czekaj)  # panel potrzebuje kilku sekund po starcie
    do {
        $url = $adresy | Where-Object { Test-Panel $_ } | Select-Object -First 1
        if ($url -or (Get-Date) -ge $koniec) { break }
        Start-Sleep -Seconds 1
    } while ($true)
    $dziala = [bool]$url
    if (-not $dziala) { if ($Auto) { exit 0 }; $url = $adresy[0] }

    $nazwa = Get-Napis "Panel M$([char]0x119)czydupka" 'AssPainer panel'
    $plik = Join-Path $Pulpit "$nazwa.url"
    if ((Test-Path -LiteralPath $plik) -and [IO.File]::ReadAllText($plik) -notmatch "(?m)^URL=$([regex]::Escape($url))/?\s*$") {
        $nazwa += ' (' + ($url -replace '^https?://' -replace '[^\w.-]+', ' ').Trim() + ')'  # tamten skrot prowadzi gdzie indziej: zostaje
        $plik = Join-Path $Pulpit "$nazwa.url"
    }
    $tresc = "[InternetShortcut]`r`nURL=$url/`r`n"
    $ikona = [IO.Path]::GetFullPath((Join-Path $katalog "app/panel/static/ikona-$wariant.ico"))
    if (Test-Path -LiteralPath $ikona) { $tresc += "IconFile=$ikona`r`nIconIndex=0`r`n" }
    $kodowanie = if ($tresc -match '[^\x00-\x7F]') { [Text.Encoding]::Unicode } else { [Text.Encoding]::ASCII }
    [IO.File]::WriteAllText($plik, $tresc, $kodowanie)

    Get-Napis "  Skrot na pulpicie: $nazwa ($url)" "  Desktop shortcut: $nazwa ($url)"
    if (-not $dziala -and $Adres) {
        Get-Napis '  Panel nie odpowiada pod tym adresem. Sprawdz, czy dziala i czy ten komputer ma do niego dostep.' `
                  '  The panel is not answering at this address. Check that it is running and that this computer may reach it.'
    } elseif (-not $dziala) {
        Get-Napis '  Panel teraz nie odpowiada. Uruchomienie: docker compose --profile panel up -d panel' `
                  '  The panel is not answering now. To start it: docker compose --profile panel up -d panel'
    }
    exit 0
} catch {
    if ($Auto) { exit 0 }
    '  ' + $_.Exception.Message
    exit 1
}
