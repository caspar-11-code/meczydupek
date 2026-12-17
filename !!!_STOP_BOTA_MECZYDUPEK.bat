@echo off
setlocal EnableExtensions DisableDelayedExpansion
title !!! STOP BOTA MECZYDUPEK !!!
rem ==========================================================================================
rem  !!! STOP BOTA MECZYDUPEK !!!
rem
rem  !!! CO ROBI TEN PLIK: ZATRZYMUJE BOTA I WSZYSTKO, CO BOT URUCHAMIA !!!
rem    1. WYLACZA AUTOSTART - zadanie "Meczydupek - autostart" w Harmonogramie zadan.
rem       !!! PO STOP BOT NIE WSTANIE SAM, NAWET PO RESTARCIE SERWERA !!!
rem    2. ZATRZYMUJE KONTENERY - bot i AI (Ollama). ZWALNIA KARTE GRAFICZNA.
rem    3. WYLACZA SYSTEM BOTA - dystrybucje WSL "meczydupek". ZWALNIA PAMIEC.
rem
rem  !!! DO CZEGO: NP. PRZED TESTAMI OBCIAZENIOWYMI SERWERA. !!!
rem  !!! PONOWNE WLACZENIE: !!!_START_BOTA_MECZYDUPEK.bat !!!
rem  !!! JAK URUCHOMIC: DWUKLIK, NA KONCIE WINDOWS <konto-bota>. ADMINISTRATOR NIE JEST POTRZEBNY. !!!
rem  !!! INNYCH DYSTRYBUCJI WSL NIE RUSZA (NIE UZYWA "wsl --shutdown"). !!!
rem  !!! RECZNIE (KROK PO KROKU): !!!_INSTRUKCJA_START_STOP_RECZNIE.txt !!!
rem ==========================================================================================
set "DISTRO=meczydupek"
set "ZADANIE=Meczydupek - autostart"
set "WSL=%ProgramFiles%\WSL\wsl.exe"
if not exist "%WSL%" set "WSL=%SystemRoot%\System32\wsl.exe"
set "WSL_UTF8=1"
set "KATALOG=%~dp0."
if not exist "%KATALOG%\docker-compose.yml" set "KATALOG=C:\meczydupek_EXE"

echo.
echo  !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
echo  !!!             STOP BOTA MECZYDUPEK               !!!
echo  !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
echo.
echo  [1/3] WYLACZAM AUTOSTART (Harmonogram zadan: "%ZADANIE%")...
schtasks /Change /TN "%ZADANIE%" /DISABLE >nul
schtasks /End /TN "%ZADANIE%" >nul 2>&1
"%WSL%" -l --running | findstr /i /c:"%DISTRO%" >nul
if errorlevel 1 goto juz_wylaczony
echo  [2/3] ZATRZYMUJE KONTENERY BOTA I AI...
"%WSL%" -d %DISTRO% -u root --cd "%KATALOG%" -- docker compose --profile ai stop
echo  [3/3] WYLACZAM SYSTEM BOTA (WSL "%DISTRO%")...
"%WSL%" --terminate %DISTRO% >nul
goto koniec

:juz_wylaczony
echo  [2/3] [3/3] SYSTEM BOTA JUZ BYL WYLACZONY.

:koniec
echo.
echo  !!! GOTOWE - BOT ZATRZYMANY. !!!
echo  !!! BOT NIE WSTANIE SAM (TAKZE PO RESTARCIE), DOPOKI NIE URUCHOMISZ: !!!
echo  !!!     !!!_START_BOTA_MECZYDUPEK.bat !!!
echo.
pause
exit /b 0
