@echo off
setlocal
cd /d "%~dp0..\.." || exit /b 1
set "CO=runtime\access\tavily_tat"
if not exist "runtime\access" mkdir "runtime\access"
if exist "%CO%" (
  del "%CO%"
  echo Tavily: DA BAT. Tra cuu truc tuyen se dung luot mien phi.
) else (
  type nul > "%CO%"
  echo Tavily: DA TAT. He thong chi tim bang chi muc tam bao.
)
echo Nhap dup lan nua de doi lai.
if not "%1"=="im" pause
endlocal
