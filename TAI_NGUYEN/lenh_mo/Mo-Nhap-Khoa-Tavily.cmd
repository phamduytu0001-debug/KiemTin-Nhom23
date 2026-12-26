@echo off
setlocal
cd /d "%~dp0..\.." || exit /b 1
chcp 65001 >nul
echo Lay khoa tai https://app.tavily.com va giu tat tinh phi Pay-as-you-go.
echo Khong gui khoa qua chat.
"runtime\env\py\Scripts\python.exe" -I -B -X utf8 backend\app\tim_tavily.py %*
pause
endlocal
