@echo off
chcp 65001 >nul
title KHANHNQ - Build EXE
color 0B

echo.
echo  =========================================
echo   BUILD KHANHNQ TECH TOOL - EXE Onedir
echo  =========================================
echo.

cd /d "%~dp0"

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo  [LOI] Khong tim thay Python!
    pause & exit /b 1
)
echo  [OK] Tim thay Python

python -m PyInstaller --version >nul 2>&1
if %errorlevel% neq 0 (
    echo  [*] Cai PyInstaller...
    python -m pip install pyinstaller --quiet
    if %errorlevel% neq 0 (
        echo  [LOI] Cai PyInstaller that bai!
        pause & exit /b 1
    )
)
echo  [OK] PyInstaller san sang

if not exist "build.spec" (
    echo  [LOI] Khong tim thay build.spec!
    pause & exit /b 1
)
if not exist "run.py" (
    echo  [LOI] Khong tim thay run.py!
    pause & exit /b 1
)

echo.
echo  [*] Don dep build cu...
if exist "dist\KHANHNQ_TECH_TOOL" rd /s /q "dist\KHANHNQ_TECH_TOOL" >nul 2>&1
if exist "build_temp"             rd /s /q "build_temp"              >nul 2>&1

echo  [*] Bat dau build (1-3 phut)...
echo.

python -m PyInstaller --workpath "build_temp" --distpath "dist" --noconfirm --clean build.spec

if %errorlevel% neq 0 (
    echo.
    echo  [LOI] Build that bai!
    pause & exit /b 1
)

echo.
echo  [*] Don dep...
rd /s /q "build_temp" >nul 2>&1

if not exist "dist\KHANHNQ_TECH_TOOL\KHANHNQ_TECH_TOOL.exe" (
    echo  [LOI] Khong tim thay EXE!
    pause & exit /b 1
)

echo.
echo  =========================================
echo   BUILD THANH CONG!
echo  =========================================
echo.
echo  EXE: %~dp0dist\KHANHNQ_TECH_TOOL\KHANHNQ_TECH_TOOL.exe
echo.
echo  Luu y: copy CA THU MUC dist\KHANHNQ_TECH_TOOL\
echo.
explorer "%~dp0dist\KHANHNQ_TECH_TOOL"
pause
