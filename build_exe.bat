@echo off
rem Builds a standalone Windows app: dist\SIB Studio Mixer\SIB Studio Mixer.exe
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  call "Install SIB Studio.bat"
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" -m pip install pyinstaller
if errorlevel 1 exit /b 1
rem all build options live in the spec file (assets, Beat Maker libraries, the SoundFont, the icon)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean "SIB Studio Mixer.spec"
if errorlevel 1 exit /b 1
if not exist "dist\SIB Studio Mixer\SIB Studio Mixer.exe" (
  echo The Windows build did not produce an executable.
  exit /b 1
)
echo.
echo Built: dist\SIB Studio Mixer\SIB Studio Mixer.exe
echo Zip the whole "dist\SIB Studio Mixer" folder to share it with your friend.
pause
