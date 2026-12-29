@echo off
title CSCD - create development login accounts
echo =======================================================================
echo   Create DEVELOPMENT-ONLY login accounts (local testing)
echo   Target: the development database only. The original database is never touched.
echo =======================================================================
echo.
rem The variables below apply to this window only. CSCD_ALLOW_SEED is the same explicit opt-in that seed.py needs.
set "CSCD_DATABASE_PATH=%LOCALAPPDATA%\CSCD\dev-data\legal_approvals.db"
set "CSCD_UPLOAD_FOLDER=%LOCALAPPDATA%\CSCD\dev-data\uploads"
set "CSCD_ALLOW_SEED=yes"
set "PYTHONPATH=%~dp0server"
cd /d "%~dp0"
python "%~dp0server\dev_accounts.py" %*
echo.
pause
