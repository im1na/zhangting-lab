@echo off
chcp 65001 >nul
cd /d "D:\漲停"
if not exist "logs" mkdir "logs"

echo ================================================== >> "logs\daily_update.log"
echo [%date% %time%] Start daily pre-market update >> "logs\daily_update.log"

".venv\Scripts\python.exe" "scripts\fetch_market_data.py" >> "logs\daily_update.log" 2>&1
if errorlevel 1 (
    echo [%date% %time%] ERROR in fetch_market_data.py >> "logs\daily_update.log"
    exit /b 1
)

".venv\Scripts\python.exe" "scripts\generate_analysis.py" >> "logs\daily_update.log" 2>&1
if errorlevel 1 (
    echo [%date% %time%] ERROR in generate_analysis.py >> "logs\daily_update.log"
    exit /b 1
)

".venv\Scripts\python.exe" "scripts\build_site.py" >> "logs\daily_update.log" 2>&1
if errorlevel 1 (
    echo [%date% %time%] ERROR in build_site.py >> "logs\daily_update.log"
    exit /b 1
)

echo [%date% %time%] Daily update completed successfully >> "logs\daily_update.log"
exit /b 0
