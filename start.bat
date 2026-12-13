@echo off
setlocal
set "FLUGEL_WORKSPACE_ROOT=%CD%"
cd /d "%~dp0"
set "FLUGEL_LOG_DIR=%~dp0Flugel_logs_cache\logs"
if not exist "%FLUGEL_LOG_DIR%" mkdir "%FLUGEL_LOG_DIR%"
if not defined FLUGEL_CONDA_ENV set "FLUGEL_CONDA_ENV=flugel"
if defined PYTHONPATH (
    set "PYTHONPATH=%~dp0;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%~dp0"
)

set "FLUGEL_CONDA="
if defined CONDA_EXE set "FLUGEL_CONDA=%CONDA_EXE%"
if not defined FLUGEL_CONDA if exist "%USERPROFILE%\anaconda3\Scripts\conda.exe" set "FLUGEL_CONDA=%USERPROFILE%\anaconda3\Scripts\conda.exe"
if not defined FLUGEL_CONDA if exist "%USERPROFILE%\miniconda3\Scripts\conda.exe" set "FLUGEL_CONDA=%USERPROFILE%\miniconda3\Scripts\conda.exe"
if not defined FLUGEL_CONDA if exist "%LOCALAPPDATA%\anaconda3\Scripts\conda.exe" set "FLUGEL_CONDA=%LOCALAPPDATA%\anaconda3\Scripts\conda.exe"
if not defined FLUGEL_CONDA for /f "delims=" %%I in ('where conda.exe 2^>nul') do if not defined FLUGEL_CONDA set "FLUGEL_CONDA=%%I"
if not defined FLUGEL_CONDA (
    echo Could not find conda. Install Anaconda/Miniconda or add conda to PATH.
    pause
    exit /b 1
)

"%FLUGEL_CONDA%" run --no-capture-output -n "%FLUGEL_CONDA_ENV%" python -c "import fastapi, uvicorn, multipart, httpx, PySide6, sounddevice, vosk, torch, soundfile, ollama, langchain_core" >nul 2>nul
if errorlevel 1 (
    echo The flugel conda environment is missing a required Qt, API, speech, or local LLM package.
    echo Install dependencies with:
    echo conda run -n flugel python -m pip install -r requirements.txt
    pause
    exit /b 1
)

call :start_service "Flugel LLM" "%~dp0Flugel_llm" 8006 service:app llm
call :start_service "Flugel LLM Cache" "%~dp0Flugel_logs_cache" 8002 service:app logs_cache
call :start_service "Flugel Executor" "%~dp0Flugel_executor" 8005 service:app executor
call :start_service "Flugel Files Internet" "%~dp0Flugel_files_internet" 8003 service:app files_internet
call :start_service "Flugel Router" "%~dp0" 8004 Flugel_router.service:app router
call :start_service "Flugel Desktop API" "%~dp0Flugel_python_webui" 8100 service:app desktop_api
call :start_service "Flugel STT" "%~dp0voice_assist" 8101 api.stt_service:app stt
call :start_service "Flugel TTS" "%~dp0voice_assist" 8102 api.tts_service:app tts
start "Flugel Desktop" /D "%~dp0voice_assist" cmd /d /k ""%FLUGEL_CONDA%" run --no-capture-output -n "%FLUGEL_CONDA_ENV%" python main.py"

echo Started Flugel services:
echo   Workspace:      %FLUGEL_WORKSPACE_ROOT%
echo   LLM:            http://127.0.0.1:8006
echo   LLM with cache: http://127.0.0.1:8002
echo   Files/Internet: http://127.0.0.1:8003
echo   Router:         http://127.0.0.1:8004
echo   Executor:       http://127.0.0.1:8005
echo   Desktop API:    http://127.0.0.1:8100
echo   STT service:    http://127.0.0.1:8101
echo   TTS service:    http://127.0.0.1:8102
echo   Desktop:        Qt application
exit /b 0

:start_service
set "FLUGEL_SERVICE_LOG=%FLUGEL_LOG_DIR%\%~5.log"
netstat -ano -p tcp | findstr /R /C:":%~3 .*LISTENING" >nul
if not errorlevel 1 (
    echo [%DATE% %TIME%] Skipping %~1: port %~3 is already in use. 1>> "%FLUGEL_SERVICE_LOG%" 2>&1
    exit /b 0
)
echo [%DATE% %TIME%] Starting %~1 on port %~3. 1>> "%FLUGEL_SERVICE_LOG%" 2>&1
start "%~1" /D "%~2" cmd /d /k ""%FLUGEL_CONDA%" run --no-capture-output -n "%FLUGEL_CONDA_ENV%" python -m uvicorn %~4 --host 127.0.0.1 --port %~3 1>> "%FLUGEL_SERVICE_LOG%" 2>&1"
exit /b 0
endlocal