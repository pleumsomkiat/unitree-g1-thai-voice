# Project server commands

When the user asks to start or stop the server, use these saved commands directly
from the project root. Do not rediscover the startup steps or run tests for a
routine start/stop.

- Start: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/server.ps1 -Action Start -Wait`
- Stop: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/server.ps1 -Action Stop`
- Status: `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/server.ps1 -Action Status`

The scripts use WSL **Ubuntu-22.04**, backend port **8000**, frontend port **3000**,
and the existing project launch scripts. The browser URL is **http://localhost:3000**.
They reuse running services, launch hidden background processes, and check only
the two local services. Inspect logs only if the command reports a failure.

Logs: `.runtime/backend-server.log`, `.runtime/backend-server.err`,
`.runtime/frontend-server.log`, `.runtime/frontend-server.err`.

Keep robot audio disabled during ordinary web testing. Starting the web server
does not authorize robot commands. Configure mobile HTTPS only when requested;
the old LAN address/certificate may no longer be valid.

Explain that cold startup can still take time to load the speech model and
compile Next.js; saving these commands avoids repeating the investigation.
