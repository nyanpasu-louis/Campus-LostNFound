@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "APP_PY="
set "BASE_PY="

set "STEP=opening the project directory"
pushd "%~dp0"
if errorlevel 1 goto :no_directory

rem Prefer the project's environment, then a compatible activated venv.
for %%V in ("%CD%\.venv" "%CD%\venv" "%VIRTUAL_ENV%") do (
    if not defined APP_PY if not "%%~V"=="" if exist "%%~fV\Scripts\python.exe" (
        "%%~fV\Scripts\python.exe" -c "import sys; sys.exit(not (sys.prefix != sys.base_prefix and sys.version_info[:2] in ((3, 11), (3, 12))))" >nul 2>&1
        if not errorlevel 1 set "APP_PY=%%~fV\Scripts\python.exe"
    )
)
if defined APP_PY goto :install_desktop

if exist ".venv" (
    echo [ERROR] .venv is unusable. Rename it and run this script again.
    goto :stop
)
for %%V in (3.12 3.11) do (
    if not defined BASE_PY (
        py -%%V -c "import sys" >nul 2>&1
        if not errorlevel 1 set "BASE_PY=py -%%V"
    )
)
if not defined BASE_PY (
    python -c "import sys; sys.exit(sys.version_info[:2] not in ((3, 11), (3, 12)))" >nul 2>&1
    if not errorlevel 1 set "BASE_PY=python"
)
if not defined BASE_PY (
    if defined CONDA_PREFIX if exist "%CONDA_PREFIX%\python.exe" (
        "%CONDA_PREFIX%\python.exe" -c "import sys; sys.exit(sys.version_info[:2] not in ((3, 11), (3, 12)))" >nul 2>&1
        if not errorlevel 1 (
            set "PATH=%CONDA_PREFIX%;%PATH%"
            set "BASE_PY=python"
        )
    )
)
if not defined BASE_PY if defined CONDA_EXE (
    for %%P in ("%CONDA_EXE%") do (
        if exist "%%~dpP..\python.exe" (
            "%%~dpP..\python.exe" -c "import sys; sys.exit(sys.version_info[:2] not in ((3, 11), (3, 12)))" >nul 2>&1
            if not errorlevel 1 (
                set "PATH=%%~dpP..;%PATH%"
                set "BASE_PY=python"
            )
        )
    )
)
if not defined BASE_PY (
    echo [ERROR] Install or activate Python 3.11 or 3.12, then run this script again.
    goto :stop
)
set "STEP=creating .venv"
echo [Setup] Creating .venv...
%BASE_PY% -m venv ".venv"
if errorlevel 1 goto :failed
set "APP_PY=%CD%\.venv\Scripts\python.exe"

:install_desktop
if /i "%~1"=="--prepare-qt" goto :prepare_qt
echo [Setup] Python: "%APP_PY%"
set "STEP=preparing pip"
"%APP_PY%" -m pip --version >nul 2>&1
if errorlevel 1 (
    "%APP_PY%" -m ensurepip
    if errorlevel 1 goto :failed
)
set "STEP=installing desktop dependencies"
echo [Setup] Checking desktop dependencies...
"%APP_PY%" -c "import subprocess, sys, tomllib; from pathlib import Path; project = tomllib.loads(Path('pyproject.toml').read_text(encoding='utf-8'))['project']; sys.exit(subprocess.call([sys.executable, '-m', 'pip', 'install', *project['dependencies'], *project['optional-dependencies']['pyside6']]))"
if errorlevel 1 goto :failed

if /i "%~1"=="--help" goto :launch
if /i "%~1"=="-h" goto :launch
set "STEP=checking for local model weights"
"%APP_PY%" -c "import sys; from main import parse_args; from app.core.config import load_config; from app.core.paths import DEFAULT_WORKSPACE_CLIP_WEIGHTS, iter_model_weight_files; config = load_config(parse_args(sys.argv[1:]).config); sys.exit(10 if iter_model_weight_files(config.resolved_model_dir()) or DEFAULT_WORKSPACE_CLIP_WEIGHTS.is_file() else 0)" %*
if errorlevel 11 goto :failed
if errorlevel 10 goto :install_ai
if errorlevel 1 goto :failed
goto :launch

:install_ai
set "STEP=installing PyTorch and torchvision"
echo [Setup] Local weights found. Checking PyTorch and torchvision...
"%APP_PY%" -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
if errorlevel 1 goto :failed
rem cn-clip 1.6.0 pins a training-only LMDB version with no Windows Python 3.12 wheel.
rem Install the inference dependencies explicitly.
set "STEP=installing Chinese-CLIP inference dependencies"
"%APP_PY%" -m pip install six timm tqdm
if errorlevel 1 goto :failed
"%APP_PY%" -m pip install --no-deps "cn-clip==1.6.0"
if errorlevel 1 goto :failed

:launch
echo [Run] Starting Campus Lost and Found...
"%APP_PY%" main.py %*
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo [ERROR] The program exited with code %RESULT%.
popd
if not "%RESULT%"=="0" if not "%CAMPUS_LAUNCH_NO_PAUSE%"=="1" pause
exit /b %RESULT%

:prepare_qt
set "STEP=preparing the PySide6 launcher"
"%APP_PY%" -c "from PySide6 import QtWidgets, QtSvg" >nul 2>&1
if errorlevel 1 (
    "%APP_PY%" start.pyw --notice
    "%APP_PY%" -c "import subprocess, sys, tomllib; from pathlib import Path; deps = tomllib.loads(Path('pyproject.toml').read_text(encoding='utf-8'))['project']['optional-dependencies']['pyside6']; sys.exit(subprocess.call([sys.executable, '-m', 'pip', 'install', *deps]))"
    if errorlevel 1 goto :failed
)
"%APP_PY%" -c "import sys; from pathlib import Path; print(Path(sys.executable).with_name('pythonw.exe'))"
if errorlevel 1 goto :failed
popd
exit /b 0

:failed
echo [ERROR] Failed while %STEP%. See the output above.
:stop
popd
if not "%CAMPUS_LAUNCH_NO_PAUSE%"=="1" pause
exit /b 1

:no_directory
echo [ERROR] Could not open the project directory.
if not "%CAMPUS_LAUNCH_NO_PAUSE%"=="1" pause
exit /b 1
