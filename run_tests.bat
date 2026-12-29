@echo off
title CSCD - run all verification suites
set "PYTHONPATH=%~dp0server;%~dp0tests"
cd /d "%~dp0"
set FAILED=0
for %%F in (
  verify_mail.py
  verify_locations.py
  verify_registration.py
  verify_branding.py
  verify_auth.py
  verify_system.py
  verify_workflow.py
  verify_chatbot.py
  verify_ai_provider.py
  verify_documents.py
  verify_projects_notifications.py
  verify_refinements.py
  verify_improvements.py
  verify_regressions.py
  verify_deploy.py
) do (
  echo.
  echo ===== %%F =====
  python "%~dp0tests\%%F"
  if errorlevel 1 set FAILED=1
)
echo.
if %FAILED%==1 (
  echo ONE OR MORE SUITES FAILED
  exit /b 1
) else (
  echo ALL SUITES PASSED
  exit /b 0
)
