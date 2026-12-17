@echo off
setlocal EnableExtensions DisableDelayedExpansion
title !!! START BOTA MECZYDUPEK !!!
rem ==========================================================================================
rem  !!! START BOTA MECZYDUPEK !!!
rem
rem  !!! CO ROBI TEN PLIK: URUCHAMIA BOTA I WSZYSTKO, CZEGO BOT POTRZEBUJE !!!
rem    1. WLACZA AUTOSTART - zadanie "Meczydupek - autostart" w Harmonogramie zadan
rem       (bot wstaje sam po kazdym restarcie serwera).
rem    2. URUCHAMIA SYSTEM BOTA - dystrybucje WSL "meczydupek" (Linux + Docker).
rem    3. URUCHAMIA KONTENERY - "meczydupek" (bot) i "meczydupek-ollama" (AI na karcie GPU 0).
rem
rem  !!! JAK URUCHOMIC: DWUKLIK, NA KONCIE WINDOWS <konto-bota>. ADMINISTRATOR NIE JEST POTRZEBNY. !!!
rem  !!! NIE RUSZA INNYCH DYSTRYBUCJI WSL ANI INNYCH PROGRAMOW NA SERWERZE. !!!
rem  !!! RECZNIE (KROK PO KROKU): !!!_INSTRUKCJA_START_STOP_RECZNIE.txt !!!
rem ==========================================================================================
set "DISTRO=meczydupek"
set "ZADANIE=Meczydupek - autostart"
set "WSL=%ProgramFiles%\WSL\wsl.exe"
if not exist "%WSL%" set "WSL=%SystemRoot%\System32\wsl.exe"
set "KATALOG=%~dp0."
if not exist "%KATALOG%\docker-compose.yml" set "KATALOG=C:\meczydupek_EXE"
set "BEZ_AUTOSTARTU="

echo.
echo  !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
echo  !!!            START BOTA MECZYDUPEK               !!!
echo  !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
echo.
echo  [1/3] WLACZAM AUTOSTART (Harmonogram zadan: "%ZADANIE%")...
schtasks /Change /TN "%ZADANIE%" /ENABLE >nul
if errorlevel 1 (
    set "BEZ_AUTOSTARTU=1"
    echo  !!! UWAGA: NIE UDALO SIE WLACZYC AUTOSTARTU - BOT RUSZY, ALE NIE WSTANIE SAM PO RESTARCIE !!!
) else (
    schtasks /Run /TN "%ZADANIE%" >nul
)
echo  [2/3] URUCHAMIAM SYSTEM BOTA (WSL "%DISTRO%" + DOCKER)...
"%WSL%" -d %DISTRO% -u root --exec sh -c "for i in $(seq 1 90); do docker info >/dev/null 2>&1 && exit 0; sleep 2; done; exit 1"
if errorlevel 1 goto blad
echo  [3/3] URUCHAMIAM KONTENERY BOTA I AI...
"%WSL%" -d %DISTRO% -u root --cd "%KATALOG%" -- docker compose --profile ai up -d
if errorlevel 1 goto blad
echo.
"%WSL%" -d %DISTRO% -u root --cd "%KATALOG%" -- docker compose --profile ai ps
echo.
echo  !!! GOTOWE - BOT DZIALA. !!!
echo  !!! STAN "healthy" PRZY BOCIE POJAWIA SIE PO OK. 2 MINUTACH. !!!
echo  !!! KONTROLA NA DISCORDZIE: /mdk-status !!!
if defined BEZ_AUTOSTARTU echo  !!! UWAGA: AUTOSTART NIE DZIALA - ZOBACZ RUNBOOK.md, CZESC "TYPOWE PROBLEMY" !!!
echo.
pause
exit /b 0

:blad
echo.
echo  !!! BLAD - BOT NIE ZOSTAL W PELNI URUCHOMIONY. !!!
echo  !!! ZOBACZ: !!!_INSTRUKCJA_START_STOP_RECZNIE.txt ORAZ RUNBOOK.md !!!
echo.
pause
exit /b 1
