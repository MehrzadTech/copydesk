@echo off
REM Build CopyDesk on Windows: creates dist\CopyDesk\ and, if Inno Setup is installed, the installer.
cd /d %~dp0\..
python -m pip install -r requirements-dev.txt || exit /b 1
python -m pytest -q tests || exit /b 1
pyinstaller installer\copydesk.spec --noconfirm || exit /b 1
where iscc >nul 2>nul && iscc installer\copydesk.iss
echo Done. App: dist\CopyDesk\CopyDesk.exe
