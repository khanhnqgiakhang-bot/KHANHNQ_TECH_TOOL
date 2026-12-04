@echo off
cd /d "%~dp0"
python run.py
if %errorlevel% neq 0 (
    echo.
    echo  [LOI] Khong chay duoc. Kiem tra Python da cai chua.
    pause
)
