@echo off
REM Build der Onefile-Konsolenanwendung bauablauf.exe unter Windows.
REM Voraussetzung: Python 3.10+ installiert und im PATH.
cd /d "%~dp0"
python -m pip install -r requirements-build.txt
python -m PyInstaller bauablauf.spec --clean --noconfirm --distpath dist --workpath build
if exist "dist\bauablauf.exe" (
    echo.
    echo Fertig: dist\bauablauf.exe
    "dist\bauablauf.exe" --help >nul && echo Smoke-Test OK || echo Smoke-Test FEHLGESCHLAGEN
) else (
    echo FEHLER: dist\bauablauf.exe wurde nicht erzeugt — siehe PyInstaller-Log oben.
    exit /b 1
)
