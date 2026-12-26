@echo off
setlocal EnableExtensions DisableDelayedExpansion
title AssPainer (Meczydupek) - start
rem ==================================================================================================
rem  START: turns the bot on, together with everything it needs
rem
rem    1. Enables autostart: the "Meczydupek - autostart" task in Task Scheduler
rem       (the bot comes back by itself after every server restart).
rem    2. Starts the bot's system: the "meczydupek" WSL distribution (Linux + Docker).
rem    3. Starts the containers: "meczydupek" (bot) and "meczydupek-ollama" (AI on the GPU).
rem    4. If the admin panel is running, puts a shortcut to it on the desktop (once; it finds the port itself).
rem
rem  How to run: double-click, on the Windows account the bot runs under. No administrator needed.
rem  Other WSL distributions and programs on the server are left alone.
rem  Step by step: START_STOP_GUIDE--en.txt          Wersja polska: START_BOT--pl.bat
rem ==================================================================================================

rem  Settings: change them if your names are different. Without AI: set "PROFILE="   No panel shortcut: set "SHORTCUT="
set "DISTRO=meczydupek"
set "TASK=Meczydupek - autostart"
set "PROFILE=--profile ai"
set "SHORTCUT=1"

set "WSL=%ProgramFiles%\WSL\wsl.exe"
if not exist "%WSL%" set "WSL=%SystemRoot%\System32\wsl.exe"
set "FOLDER=%~dp0."
if not exist "%FOLDER%\docker-compose.yml" set "FOLDER=C:\meczydupek_EXE"
set "NO_AUTOSTART="

echo.
echo   AssPainer (Meczydupek) - start
echo   ----------------------------------------------------------------
echo   [1/3] Enabling autostart (Task Scheduler: %TASK%)...
schtasks /Change /TN "%TASK%" /ENABLE >nul
if errorlevel 1 (
    set "NO_AUTOSTART=1"
    echo         WARNING: autostart could not be enabled. The bot will start now, but not after a restart.
) else (
    schtasks /Run /TN "%TASK%" >nul
)
echo   [2/3] Starting the bot's system (WSL %DISTRO% + Docker)...
"%WSL%" -d %DISTRO% -u root --exec sh -c "for i in $(seq 1 90); do docker info >/dev/null 2>&1 && exit 0; sleep 2; done; exit 1"
if errorlevel 1 goto failed
echo   [3/3] Starting the containers...
"%WSL%" -d %DISTRO% -u root --cd "%FOLDER%" -- docker compose %PROFILE% up -d
if errorlevel 1 goto failed
echo.
"%WSL%" -d %DISTRO% -u root --cd "%FOLDER%" -- docker compose %PROFILE% ps
echo.
set "SCRIPT=%FOLDER%\deploy\skrot_panelu.ps1"
if defined SHORTCUT if exist "%SCRIPT%" (
    "%WSL%" -d %DISTRO% -u root -- docker inspect meczydupek-panel >nul 2>&1 && powershell -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" -Auto
)
echo   DONE. The bot is running.
echo   It shows as healthy after about 2 minutes. Check on Discord: /admin-status
if defined NO_AUTOSTART echo   WARNING: autostart is not working. See RUNBOOK.md, Troubleshooting.
echo.
pause
exit /b 0

:failed
echo.
echo   ERROR. The bot did not start completely.
echo   See START_STOP_GUIDE--en.txt and RUNBOOK.md.
echo.
pause
exit /b 1
