@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Meczydupek - stop
rem ==================================================================================================
rem  STOP: wylacza bota i wszystko, co bot uruchomil
rem
rem    1. Wylacza autostart: zadanie "Meczydupek - autostart" w Harmonogramie zadan.
rem       Po STOP bot nie wstanie sam, takze po restarcie serwera.
rem    2. Zatrzymuje kontenery: bota i AI (Ollama). Zwalnia karte graficzna.
rem    3. Wylacza system bota: dystrybucje WSL "meczydupek". Zwalnia pamiec.
rem
rem  Jak uruchomic: dwuklik na koncie Windows, na ktorym dziala bot. Administrator nie jest potrzebny.
rem  Innych dystrybucji WSL ten plik nie rusza (nie uzywa "wsl --shutdown").
rem  Ponowne wlaczenie: START_BOT--pl.bat
rem  Krok po kroku: START_STOP_GUIDE--pl.txt         English version: STOP_BOT--en.bat
rem ==================================================================================================

rem  Ustawienia: zmien, jesli masz inne nazwy. Bez AI: set "PROFIL="
set "DISTRO=meczydupek"
set "ZADANIE=Meczydupek - autostart"
set "PROFIL=--profile ai"

set "WSL=%ProgramFiles%\WSL\wsl.exe"
if not exist "%WSL%" set "WSL=%SystemRoot%\System32\wsl.exe"
set "KATALOG=%~dp0."
if not exist "%KATALOG%\docker-compose.yml" set "KATALOG=C:\meczydupek_EXE"
set "WSL_UTF8=1"

echo.
echo   Meczydupek - stop
echo   ----------------------------------------------------------------
echo   [1/3] Wylaczam autostart (Harmonogram zadan: %ZADANIE%)...
schtasks /Change /TN "%ZADANIE%" /DISABLE >nul
schtasks /End /TN "%ZADANIE%" >nul 2>&1
"%WSL%" -l --running | findstr /i /c:"%DISTRO%" >nul
if errorlevel 1 goto juz_wylaczony
echo   [2/3] Zatrzymuje kontenery...
"%WSL%" -d %DISTRO% -u root --cd "%KATALOG%" -- docker compose %PROFIL% stop
echo   [3/3] Wylaczam system bota (WSL %DISTRO%)...
"%WSL%" --terminate %DISTRO% >nul
goto koniec

:juz_wylaczony
echo   [2/3] [3/3] System bota juz byl wylaczony.

:koniec
echo.
echo   GOTOWE. Bot zatrzymany.
echo   Nie wstanie sam, takze po restarcie serwera, dopoki nie uruchomisz START_BOT--pl.bat
echo.
pause
exit /b 0
