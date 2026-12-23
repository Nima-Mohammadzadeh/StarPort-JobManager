# Updater closes the app: plan

Spec: `../specs/2026-12-22-updater-closes-app-design.md`

1. `host_stop.py`: `Gate` (`enter`, `leave`, `work()`, `stop(timeout, idle)`), and the token file `.stop-token`.
2. `app.py`: count saves, refuse them while stopping, wrap background work, `POST /api/host/stop`, exit code 42.
3. `update.py`: `request_stop(root, host, port)` before `hold_port`; fall back to closing by hand.
4. `run.bat`: close the window on exit code 42. Changelog, README, `.gitignore`.

Each step is test-first: `tests/test_host_stop.py`, `tests/test_update.py`.
