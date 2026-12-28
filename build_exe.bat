@echo off
rem Builds a standalone Windows app: dist\SIB Studio Mixer\SIB Studio Mixer.exe
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call "Install SIB Studio.bat"
".venv\Scripts\python.exe" -m pip install pyinstaller
rem all build options live in the spec file (assets, Beat Maker libraries, the SoundFont, the icon)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean "SIB Studio Mixer.spec"
echo.
echo Built: dist\SIB Studio Mixer\SIB Studio Mixer.exe
echo Zip the whole "dist\SIB Studio Mixer" folder to share it with your friend.
pause
