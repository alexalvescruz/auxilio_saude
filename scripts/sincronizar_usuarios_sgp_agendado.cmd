@echo off
setlocal

for %%I in ("%~dp0..") do set "BASE_DIR=%%~fI"
set "PYTHON_EXE=%BASE_DIR%\.venv\Scripts\python.exe"
set "PLAYWRIGHT_BROWSERS_PATH=%BASE_DIR%\.playwright-browsers"

if not exist "%PYTHON_EXE%" (
    echo Python da virtualenv nao encontrado em "%PYTHON_EXE%".
    exit /b 1
)

if not exist "%PLAYWRIGHT_BROWSERS_PATH%" (
    mkdir "%PLAYWRIGHT_BROWSERS_PATH%"
)

set "PLAYWRIGHT_HAS_CHROMIUM="
for /f "delims=" %%I in ('dir /b /ad "%PLAYWRIGHT_BROWSERS_PATH%\chromium-*" 2^>nul') do set "PLAYWRIGHT_HAS_CHROMIUM=1"

if not defined PLAYWRIGHT_HAS_CHROMIUM (
    echo Chromium do Playwright nao encontrado em "%PLAYWRIGHT_BROWSERS_PATH%". Instalando...
    "%PYTHON_EXE%" -m playwright install chromium
    if errorlevel 1 (
        echo Falha ao instalar o Chromium do Playwright.
        exit /b 1
    )
)

cd /d "%BASE_DIR%"

if "%~1"=="" (
    "%PYTHON_EXE%" manage.py sincronizar_usuarios_sgp_agendado --settings=config.settings.dev
) else (
    "%PYTHON_EXE%" manage.py sincronizar_usuarios_sgp_agendado --settings=config.settings.dev %*
)

endlocal
