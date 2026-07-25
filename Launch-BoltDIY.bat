@echo off
REM Bolt.diy Docker Launcher
REM Launches Bolt.diy with MiniMax and DeepSeek providers

echo ========================================
echo   Bolt.diy Docker Launcher
echo   Providers: MiniMax + DeepSeek
echo ========================================
echo.

REM Check if running with administrator privileges
net session >nul 2>&1
if %errorLevel% == 0 (
    echo Running with administrator privileges.
    echo.
)

REM Set execution policy temporarily for this session
powershell -Command "Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force" >nul 2>&1

REM Launch the PowerShell script
powershell -NoExit -ExecutionPolicy Bypass -File "G:\Github\Bolt.DIY\Launch-BoltDIY.ps1"

if %errorlevel% neq 0 (
    echo.
    echo Failed to launch Bolt.diy. Please check the error above.
    echo.
    pause
    exit /b 1
)
