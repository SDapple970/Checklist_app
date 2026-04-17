@echo off
setlocal
cd /d %~dp0

python -m pip install --upgrade pip
python -m pip install pyinstaller==6.16.0

pyinstaller --noconfirm --clean --onefile --windowed --name WeekendRoutineApp weekend_eq_checklist_app.py

echo Build finished. EXE is in dist\WeekendRoutineApp.exe
endlocal
