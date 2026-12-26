@echo off
setlocal
cd /d "%~dp0" || exit /b 1
"runtime\env\py\Scripts\python.exe" -I -B -X utf8 M03\demo.py --m04 %*
if errorlevel 1 (
    pause
    exit /b 1
)
endlocal
