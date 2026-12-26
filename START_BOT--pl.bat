@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Meczydupek - start
rem ==================================================================================================
rem  START: wlacza bota i wszystko, czego potrzebuje
rem
rem    1. Wlacza autostart: zadanie "Meczydupek - autostart" w Harmonogramie zadan
rem       (bot wstaje sam po kazdym restarcie serwera).
rem    2. Uruchamia system bota: dystrybucje WSL "meczydupek" (Linux + Docker).
rem    3. Uruchamia kontenery: "meczydupek" (bot) i "meczydupek-ollama" (AI na karcie graficznej).
rem    4. Jesli dziala panel administratora, robi do niego skrot na pulpicie (raz; port znajduje sam).
rem
rem  Jak uruchomic: dwuklik na koncie Windows, na ktorym dziala bot. Administrator nie jest potrzebny.
rem  Innych dystrybucji WSL ani programow na serwerze ten plik nie rusza.
rem  Krok po kroku: START_STOP_GUIDE--pl.txt         English version: START_BOT--en.bat
rem ==================================================================================================

rem  Ustawienia: zmien, jesli masz inne nazwy. Bez AI: set "PROFIL="   Bez skrotu do panelu: set "SKROT="
set "DISTRO=meczydupek"
set "ZADANIE=Meczydupek - autostart"
set "PROFIL=--profile ai"
set "SKROT=1"

set "WSL=%ProgramFiles%\WSL\wsl.exe"
if not exist "%WSL%" set "WSL=%SystemRoot%\System32\wsl.exe"
set "KATALOG=%~dp0."
if not exist "%KATALOG%\docker-compose.yml" set "KATALOG=C:\meczydupek_EXE"
set "BEZ_AUTOSTARTU="

echo.
echo   Meczydupek - start
echo   ----------------------------------------------------------------
echo   [1/3] Wlaczam autostart (Harmonogram zadan: %ZADANIE%)...
schtasks /Change /TN "%ZADANIE%" /ENABLE >nul
if errorlevel 1 (
    set "BEZ_AUTOSTARTU=1"
    echo         UWAGA: nie udalo sie wlaczyc autostartu. Bot ruszy teraz, ale nie wstanie po restarcie.
) else (
    schtasks /Run /TN "%ZADANIE%" >nul
)
echo   [2/3] Uruchamiam system bota (WSL %DISTRO% + Docker)...
"%WSL%" -d %DISTRO% -u root --exec sh -c "for i in $(seq 1 90); do docker info >/dev/null 2>&1 && exit 0; sleep 2; done; exit 1"
if errorlevel 1 goto blad
echo   [3/3] Uruchamiam kontenery...
"%WSL%" -d %DISTRO% -u root --cd "%KATALOG%" -- docker compose %PROFIL% up -d
if errorlevel 1 goto blad
echo.
"%WSL%" -d %DISTRO% -u root --cd "%KATALOG%" -- docker compose %PROFIL% ps
echo.
set "SKRYPT=%KATALOG%\deploy\skrot_panelu.ps1"
if defined SKROT if exist "%SKRYPT%" (
    "%WSL%" -d %DISTRO% -u root -- docker inspect meczydupek-panel >nul 2>&1 && powershell -NoProfile -ExecutionPolicy Bypass -File "%SKRYPT%" -Auto
)
echo   GOTOWE. Bot dziala.
echo   Stan healthy pojawia sie po ok. 2 minutach. Kontrola na Discordzie: /mdk-status
if defined BEZ_AUTOSTARTU echo   UWAGA: autostart nie dziala. Zobacz RUNBOOK.pl.md, Typowe problemy.
echo.
pause
exit /b 0

:blad
echo.
echo   BLAD. Bot nie zostal w pelni uruchomiony.
echo   Zobacz START_STOP_GUIDE--pl.txt oraz RUNBOOK.pl.md.
echo.
pause
exit /b 1
