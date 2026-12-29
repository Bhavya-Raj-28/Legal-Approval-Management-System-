@echo off
title CSCD - run the daily reminder check (development database)
echo =======================================================================
echo   Run the daily due-date / renewal reminder check
echo   Target: the development database only. The original database is never touched.
echo.
echo   Usage:  run_notification_check.bat                       (today)
echo           run_notification_check.bat --date 2026-11-25     (pretend it is that day)
echo           run_notification_check.bat --dry-run             (show, write nothing)
echo =======================================================================
echo.
set "CSCD_DATABASE_PATH=%LOCALAPPDATA%\CSCD\dev-data\legal_approvals.db"
set "CSCD_UPLOAD_FOLDER=%LOCALAPPDATA%\CSCD\dev-data\uploads"
set "PYTHONPATH=%~dp0server"
cd /d "%~dp0"
python "%~dp0server\run_notifications.py" %*
echo.
pause
