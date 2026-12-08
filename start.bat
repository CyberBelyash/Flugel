@echo off
setlocal
set "FLUGEL_WORKSPACE_ROOT=%CD%"
cd /d "%~dp0"

set "FLUGEL_PYTHON=%USERPROFILE%\anaconda3\envs\flugel\python.exe"
if not exist "%FLUGEL_PYTHON%" (
    echo Could not find the flugel Anaconda environment at:
    echo   %FLUGEL_PYTHON%
    pause
    exit /b 1
)

"%FLUGEL_PYTHON%" -c "import fastapi, uvicorn, multipart, edge_tts" >nul 2>nul
if errorlevel 1 (
    echo A required web or audio package is missing from the flugel environment. Install dependencies with:
    echo "%FLUGEL_PYTHON%" -m pip install -r requirements.txt
    pause
    exit /b 1
)

call :start_service "Flugel LLM" "%~dp0Flugel_llm" 8006 service:app
call :start_service "Flugel LLM Cache" "%~dp0Flugel_logs_cache" 8002 service:app
call :start_service "Flugel Executor" "%~dp0Flugel_executor" 8005 service:app
call :start_service "Flugel Files Internet" "%~dp0Flugel_files_internet" 8003 service:app
call :start_service "Flugel Router" "%~dp0" 8004 Flugel_router.service:app
call :start_service "Flugel Python WebUI" "%~dp0Flugel_python_webui" 8100 service:app

echo Started Flugel services:
echo   Workspace:      %FLUGEL_WORKSPACE_ROOT%
echo   LLM:            http://127.0.0.1:8006
echo   LLM with cache: http://127.0.0.1:8002
echo   Files/Internet: http://127.0.0.1:8003
echo   Router:         http://127.0.0.1:8004
echo   Executor:       http://127.0.0.1:8005
echo   WebUI:          http://127.0.0.1:8100
exit /b 0

:start_service
netstat -ano -p tcp | findstr /R /C:":%~3 .*LISTENING" >nul
if not errorlevel 1 (
    echo Skipping %~1: port %~3 is already in use.
    exit /b 0
)
start "%~1" /D "%~2" cmd /k ""%FLUGEL_PYTHON%" -m uvicorn %~4 --host 127.0.0.1 --port %~3"
exit /b 0
endlocal