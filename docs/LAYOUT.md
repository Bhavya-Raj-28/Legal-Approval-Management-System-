# Project layout

```
CSCD/
  client/           Frontend assets
    static/         JS, CSS, images (served at /static/…)
    templates/      Flask HTML shell
  server/           Python application
    app.py          Flask entrypoint
    …
  tests/            Automated verification suites
  docs/             Documentation
  legal_approvals.db   Original OneDrive database (never touched)
  run_app.bat       Starts the server against LocalAppData dev-data
  run_tests.bat     Runs every verify_*.py suite
  .env              SMTP and local secrets (not committed)
```

`PYTHONPATH` must include `server/` (the batch files set this). Tests also import `tests/_bootstrap.py` so `import app` resolves.
