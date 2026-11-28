@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "worldRoot=%LOCALAPPDATA%\holoocean"
if defined HOLODECKPATH set "worldRoot=%HOLODECKPATH%"
set "relativeGame=worlds\CaveWorld\Windows\Holodeck\Binaries\Win64\Holodeck.exe"
set "version=%~1"
if "%version%"=="" (
    set "version=2.3.0"
    if exist "%worldRoot%\2.4.0\%relativeGame%" set "version=2.4.0"
)
if not "%version%"=="2.3.0" if not "%version%"=="2.4.0" (
    echo Usage: explore_cave.cmd [2.3.0 or 2.4.0]
    exit /b 2
)
set "game=%worldRoot%\%version%\%relativeGame%"
if not exist "%game%" (
    echo CaveWorld for HoloOcean %version% is missing. Run install_world.ps1 first.
    exit /b 1
)
start "" "%game%" /Game/CaveWorld/UuvCaveExplore -windowed -ResX=1280 -ResY=720 -TicksPerSec=60 -ExecCmds="t.MaxFPS 60" -DefaultViewportMouseCaptureMode=CapturePermanently_IncludingInitialMouseDown
