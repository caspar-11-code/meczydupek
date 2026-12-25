@echo off
setlocal EnableExtensions DisableDelayedExpansion
title AssPainer (Meczydupek) - stop
rem ==================================================================================================
rem  STOP: turns the bot off, together with everything it started
rem
rem    1. Disables autostart: the "Meczydupek - autostart" task in Task Scheduler.
rem       After STOP the bot stays off, also after a server restart.
rem    2. Stops the containers: the bot and the AI (Ollama). Frees the graphics card.
rem    3. Shuts down the bot's system: the "meczydupek" WSL distribution. Frees the memory.
rem
rem  How to run: double-click, on the Windows account the bot runs under. No administrator needed.
rem  Other WSL distributions are left alone (this file never uses "wsl --shutdown").
rem  To turn the bot back on: START_BOT--en.bat
rem  Step by step: START_STOP_GUIDE--en.txt          Wersja polska: STOP_BOT--pl.bat
rem ==================================================================================================

rem  Settings: change them if your names are different. Without AI: set "PROFILE="
set "DISTRO=meczydupek"
set "TASK=Meczydupek - autostart"
set "PROFILE=--profile ai"

set "WSL=%ProgramFiles%\WSL\wsl.exe"
if not exist "%WSL%" set "WSL=%SystemRoot%\System32\wsl.exe"
set "FOLDER=%~dp0."
if not exist "%FOLDER%\docker-compose.yml" set "FOLDER=C:\meczydupek_EXE"
set "WSL_UTF8=1"

echo.
echo   AssPainer (Meczydupek) - stop
echo   ----------------------------------------------------------------
echo   [1/3] Disabling autostart (Task Scheduler: %TASK%)...
schtasks /Change /TN "%TASK%" /DISABLE >nul
schtasks /End /TN "%TASK%" >nul 2>&1
"%WSL%" -l --running | findstr /i /c:"%DISTRO%" >nul
if errorlevel 1 goto already_off
echo   [2/3] Stopping the containers...
"%WSL%" -d %DISTRO% -u root --cd "%FOLDER%" -- docker compose %PROFILE% stop
echo   [3/3] Shutting down the bot's system (WSL %DISTRO%)...
"%WSL%" --terminate %DISTRO% >nul
goto finish

:already_off
echo   [2/3] [3/3] The bot's system was already off.

:finish
echo.
echo   DONE. The bot is stopped.
echo   It stays off, also after a server restart, until you run START_BOT--en.bat
echo.
pause
exit /b 0
