@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title Kiem tra nguon tin tieng Viet

set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo [LOI] Chua co moi truong .venv. Lam theo muc "Cai dat" trong README.md roi chay lai.
  goto :fail
)
"%PY%" -c "import streamlit, torch, transformers, py_vncorenlp" 2>nul
if errorlevel 1 (
  echo [LOI] Thieu thu vien. Chay: .venv\Scripts\python.exe -m pip install -r requirements.txt
  goto :fail
)
set "MODEL=models\rt_v4_augmented\best_model\model.safetensors"
set "SIZE=0"
if exist "%MODEL%" for %%F in ("%MODEL%") do set "SIZE=%%~zF"
if %SIZE% LSS 100000000 (
  echo [LOI] Chua tai du model RT-V4. Chay: git lfs pull --include="models/rt_v4_augmented/**,models/rt_v2_balanced/**,models/vncorenlp/**"
  goto :fail
)
where java >nul 2>nul
if errorlevel 1 if not exist "tools\java17" (
  echo [LOI] Chua co Java. Cai Java 17 tro len, vi du tai https://adoptium.net
  goto :fail
)
if not exist ".env" echo [Luu y] Chua co file .env nen chi tra kho tren may, khong tim tren web.

echo Dang mo ung dung tai http://localhost:8501
echo Giu cua so nay mo trong luc dung. Nhan Ctrl+C hoac dong cua so de tat.
set "VFC_PRELOAD=1"
"%PY%" -m streamlit run app.py --server.port 8501 --server.address localhost
if errorlevel 1 goto :fail
exit /b 0

:fail
echo.
pause
exit /b 1
