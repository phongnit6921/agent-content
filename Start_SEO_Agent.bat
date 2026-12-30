@echo off
chcp 65001 >nul
setlocal EnableExtensions
title SchoolDo SEO Agent Platform

set "ROOT_DIR=%~dp0"
set "BACKEND_DIR=%ROOT_DIR%backend"
set "FRONTEND_DIR=%ROOT_DIR%frontend"
set "PYTHON_EXE=%BACKEND_DIR%\.venv\Scripts\python.exe"
set "APP_URL=http://127.0.0.1:8000"

echo ============================================================
echo   SCHOOLDO SEO AGENT PLATFORM - 1-CLICK LAUNCHER
echo ============================================================
echo.

REM 1. Kiem tra moi truong Python .venv
if not exist "%PYTHON_EXE%" goto :missing_venv

REM 2. Neu dang co tien trinh SEO Agent cu giu cong 8000 thi tat han de khoi dong lai ban moi nhat
powershell -NoProfile -Command "$conns = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue; if (-not $conns) { exit 0 }; $procIds = $conns | Select-Object -ExpandProperty OwningProcess -Unique; foreach ($procId in $procIds) { $proc = Get-CimInstance Win32_Process -Filter \"ProcessId=$procId\" -ErrorAction SilentlyContinue; if ($proc -and ($proc.Name -match 'python|uvicorn' -or $proc.CommandLine -match 'src\.api\.server|uvicorn')) { Write-Host \"[INFO] Dang tat tien trinh SEO Agent cu (PID $procId) de nap ban moi...\"; taskkill /PID $procId /T /F | Out-Null } else { Write-Host \"[LOI] Cong 8000 dang bi chiem boi tien trinh khac: $($proc.Name) (PID $procId)\"; exit 2 } }; for ($i = 0; $i -lt 20; $i++) { if (-not (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)) { exit 0 }; Start-Sleep -Milliseconds 250 }; exit 0"
if "%errorlevel%"=="2" (
    echo.
    pause
    exit /b 1
)

REM 3. Kiem tra ban build giao dien frontend\dist (tu build lai neu chua co hoac ma nguon moi hon)
if not exist "%FRONTEND_DIR%\dist\index.html" goto :build_frontend
powershell -NoProfile -Command "$dist = (Get-Item '%FRONTEND_DIR%\dist\index.html').LastWriteTimeUtc; $newer = Get-ChildItem '%FRONTEND_DIR%\src' -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTimeUtc -gt $dist } | Select-Object -First 1; if ($newer) { exit 1 } else { exit 0 }" >nul 2>&1
if "%errorlevel%"=="1" goto :build_frontend

:start_server
echo [1/2] Dang khoi dong SEO Agent Backend + Web Dashboard...
echo       Dia chi Web UI  : %APP_URL%
echo       Dia chi API Docs: %APP_URL%/docs
echo.
echo [LUU Y] Giu cua so nay mo trong khi dung Agent.
echo         Muon tat Agent, chi can dong cua so nay hoac bam Ctrl + C.
echo         Muon khoi dong lai sau khi cap nhat code, chi can chay lai file nay.
echo ============================================================
echo.

REM 4. Chay ngam script cho server san sang roi tu dong mo trinh duyet
start "" /min powershell -NoProfile -WindowStyle Hidden -Command "for ($i = 0; $i -lt 60; $i++) { try { $r = Invoke-RestMethod -Uri '%APP_URL%/api/health' -TimeoutSec 1; if ($r.status -eq 'ok') { Start-Process '%APP_URL%'; break } } catch {} Start-Sleep -Milliseconds 500 }"

REM 5. Khoi chay FastAPI truc tiep bang python.exe (tranh sot tien trinh ngam khi dong cua so)
pushd "%BACKEND_DIR%"
"%PYTHON_EXE%" -m uvicorn src.api.server:app --host 127.0.0.1 --port 8000
set "EXIT_CODE=%errorlevel%"
popd

echo.
if not "%EXIT_CODE%"=="0" (
    echo [LOI] Server da dung voi ma loi %EXIT_CODE%.
    echo Kiem tra xem cong 8000 co dang bi ung dung khac chiem khong.
    pause
)
exit /b %EXIT_CODE%

:build_frontend
echo [INFO] Dang cap nhat ban build giao dien frontend\dist...
pushd "%FRONTEND_DIR%"
if not exist "node_modules" (
    echo [INFO] Dang cai dat thu vien frontend bang npm install...
    call npm install
    if errorlevel 1 (
        echo [LOI] npm install that bai. Hay kiem tra da cai Node.js chua.
        popd
        pause
        exit /b 1
    )
)
call npm run build
if errorlevel 1 (
    echo [LOI] Build frontend that bai.
    popd
    pause
    exit /b 1
)
popd
echo [OK] Build giao dien thanh cong!
echo.
goto :start_server

:missing_venv
echo [LOI] Khong tim thay backend\.venv\Scripts\python.exe
echo Hay cai dat moi truong Python trong thu muc backend truoc:
echo   cd backend
echo   uv venv --python 3.12 .venv
echo   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
echo.
pause
exit /b 1
