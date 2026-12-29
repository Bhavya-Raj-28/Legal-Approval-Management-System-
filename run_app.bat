@echo off
title Legal Approval Management System - My Home Group
echo =======================================================================
echo   LEGAL APPROVAL MANAGEMENT SYSTEM - MY HOME GROUP
echo   Designed for the Legal Department of My Home Group
echo =======================================================================
echo.
echo DEVELOPMENT CONFIGURATION (explicit; the app has no default locations)
set "CSCD_DATABASE_PATH=%LOCALAPPDATA%\CSCD\dev-data\legal_approvals.db"
set "CSCD_UPLOAD_FOLDER=%LOCALAPPDATA%\CSCD\dev-data\uploads"
set "PYTHONPATH=%~dp0server"
rem Reminder and alert emails are paused. Delete this line (or set it to no) to send them again.
set "CSCD_DISABLE_EMAIL=yes"
echo   Database: %CSCD_DATABASE_PATH%
echo   Uploads:  %CSCD_UPLOAD_FOLDER%
echo   Emails:   PAUSED (CSCD_DISABLE_EMAIL=yes in run_app.bat)
echo.
echo Starting server...3
echo Access the application in your browser at: http://127.0.0.1:5000
echo.
cd /d "%~dp0"
python "%~dp0server\app.py"
pause

