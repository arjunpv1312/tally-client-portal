@echo off
setlocal
title TallySync - Tally Sync Launcher
pushd "%~dp0"
set "SILENT=0"
if /I "%~1"=="--silent" set "SILENT=1"
echo [%date% %time%] Launcher started.>>"%~dp0sync_worker.log"

echo ============================================================
echo                 TallySync Tally Sync Engine
echo ============================================================
echo.

echo [1/3] Checking Python installation...
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] Python 3.10 or later was not found.
        echo Install Python and ensure it is available in PATH, then try again.
        echo [%date% %time%] ERROR: Python 3.10 or later was not found.>>"%~dp0sync_worker.log"
        if "%SILENT%"=="0" pause
        popd
        exit /b 1
    )
    set "PYTHON=python"
) else (
    set "PYTHON=py -3"
)

echo [2/3] Checking configuration (.env)...
if not exist ".env" (
    if not exist ".env.example" (
        echo [ERROR] .env.example is missing. Restore it from the project files.
        echo [%date% %time%] ERROR: .env.example is missing.>>"%~dp0sync_worker.log"
        if "%SILENT%"=="0" pause
        popd
        exit /b 1
    )
    copy ".env.example" ".env" >nul
    echo A .env file was created from .env.example.
    echo Update its Supabase settings, Company ID, and Tally company name.
    echo [%date% %time%] Created .env from .env.example; configuration is required.>>"%~dp0sync_worker.log"
    if "%SILENT%"=="0" (
        notepad ".env"
        echo Save the file, then run this launcher again.
        pause
    ) else (
        echo Silent mode does not open an editor. Configure .env, then run this launcher again.
    )
    popd
    exit /b 1
)
%PYTHON% tally_sync.py --validate-config >>"%~dp0sync_worker.log" 2>&1
if errorlevel 1 (
    echo.
    echo [ERROR] Configuration validation failed. Update .env and try again.
    echo [%date% %time%] ERROR: Configuration validation failed; see preceding log entries.>>"%~dp0sync_worker.log"
    if "%SILENT%"=="0" pause
    popd
    exit /b 1
)

echo [3/3] Starting Tally sync daemon (30-minute interval)...
echo Press Ctrl+C to stop the daemon; it will attempt a final sync.
echo.
%PYTHON% tally_sync.py >>"%~dp0sync_worker.log" 2>&1
if errorlevel 1 (
    echo.
    echo [ERROR] Sync failed. Check sync_worker.log, .env, and TallyPrime,
    echo then run this launcher again.
    echo [%date% %time%] ERROR: Sync daemon exited unsuccessfully.>>"%~dp0sync_worker.log"
    if "%SILENT%"=="0" pause
    popd
    exit /b 1
)

echo.
echo Sync finished successfully.
echo [%date% %time%] Sync daemon exited successfully.>>"%~dp0sync_worker.log"
if "%SILENT%"=="0" pause
popd
exit /b 0
