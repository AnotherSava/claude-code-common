---
created: 2026-11-28 23:34:14
---

# Stop deploy-dev-server.sh waiting 40 s for a port after the dev command has already exited

When DEV_CMD dies in its first second (Docker Desktop down, so docker compose up fails), step 4 of claude/skills/deploy/scripts/deploy-dev-server.sh still polls the port for 40 s before printing timed out. Since 2026-11-28 the failure prints the error log's last lines, but the wait remains. Stopping early needs the launched process's PID, which neither branch keeps (Windows starts cmd.exe via Start-Process without -PassThru; macOS forks a nohup subshell that exits at once), and a rule for dev scripts that start their server in the background and exit, which a launcher-exited check would misreport as exited before binding. Requested by the scheduler session.
