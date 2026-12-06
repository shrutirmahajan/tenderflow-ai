@echo off
setlocal
cd /d "%~dp0"
echo Starting TenderFlow...
python -c "import fastapi, pymupdf, openpyxl, rapidocr_onnxruntime" 2>nul
if errorlevel 1 (
    echo Installing required packages for first-time setup...
    python -m pip install -r requirements.txt
)
python run.py
pause
