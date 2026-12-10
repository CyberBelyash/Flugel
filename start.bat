@echo off
setlocal
set "FLUGEL_WORKSPACE_ROOT=%CD%"
cd /d "%~dp0"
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

"%FLUGEL_CONDA%" run --no-capture-output -n flugel python -c "import fastapi, uvicorn, multipart, httpx, PySide6, sounddevice, vosk, torch, soundfile, ollama, langchain_core" >nul 2>nul
if errorlevel 1 (
    echo The flugel conda environment is missing a required Qt, API, speech, or local LLM package.
    echo Install dependencies with:
    echo conda run -n flugel python -m pip install -r voice_assist\requirements.txt
    pause
    exit /b 1
)

call :start_service "Flugel LLM" "%~dp0Flugel_llm" 8006 service:app
call :start_service "Flugel LLM Cache" "%~dp0Flugel_logs_cache" 8002 service:app
call :start_service "Flugel Executor" "%~dp0Flugel_executor" 8005 service:app
call :start_service "Flugel Files Internet" "%~dp0Flugel_files_internet" 8003 service:app
call :start_service "Flugel Router" "%~dp0" 8004 Flugel_router.service:app
call :start_service "Flugel Desktop API" "%~dp0Flugel_python_webui" 8100 service:app
call :start_service "Flugel STT" "%~dp0voice_assist" 8101 api.stt_service:app
call :start_service "Flugel TTS" "%~dp0voice_assist" 8102 api.tts_service:app
start "Flugel Desktop" /D "%~dp0voice_assist" cmd /k ""%FLUGEL_CONDA%" run --no-capture-output -n flugel python main.py"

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
netstat -ano -p tcp | findstr /R /C:":%~3 .*LISTENING" >nul
if not errorlevel 1 (
    echo Skipping %~1: port %~3 is already in use.
    exit /b 0
)
start "%~1" /D "%~2" cmd /k ""%FLUGEL_CONDA%" run --no-capture-output -n flugel python -m uvicorn %~4 --host 127.0.0.1 --port %~3"
exit /b 0
endlocal