"""Local server status and guarded shutdown; uses only the Python standard library."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
SERVICES = {'backend': 8000, 'frontend': 3000}
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ports():
    result = {}
    for name, port in SERVICES.items():
        with socket.socket() as sock:
            sock.settimeout(0.3)
            listening = sock.connect_ex(('127.0.0.1', port)) == 0
        owners = []
        if listening:
            listing = subprocess.run(['ss', '-ltnp', f'sport = :{port}'],
                                     capture_output=True, text=True, check=True).stdout
            for pid in sorted(set(map(int, re.findall(r'pid=(\d+)', listing)))):
                try:
                    proc = Path('/proc') / str(pid)
                    cwd = (proc / 'cwd').resolve(strict=True)
                    command = (proc / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')
                    expected_cwd = ROOT if name == 'backend' else ROOT / 'frontend'
                    expected_command = ('uvicorn' in command and 'backend.app.main:app' in command
                                        if name == 'backend' else 'next-server' in command or 'next dev' in command)
                    owners.append({'pid': pid, 'project': cwd == expected_cwd and expected_command})
                except (OSError, ValueError):
                    owners.append({'pid': pid, 'project': False})
        result[name] = {'port': port, 'listening': listening,
                        'owned': bool(owners) and all(owner['project'] for owner in owners),
                        'pids': [owner['pid'] for owner in owners]}
    return result


def health(name):
    path = '/health' if name == 'backend' else '/'
    try:
        with HTTP.open(f'http://127.0.0.1:{SERVICES[name]}{path}', timeout=2) as response:
            return response.status == 200
    except (OSError, TimeoutError):
        return False


def status():
    with ThreadPoolExecutor(max_workers=2) as pool:
        ready = dict(zip(SERVICES, pool.map(health, SERVICES)))
    return {'url': 'http://localhost:3000', 'ready': all(ready.values()), 'services': ready}


def stop():
    state = ports()
    foreign = [info['port'] for info in state.values() if info['listening'] and not info['owned']]
    if foreign:
        raise RuntimeError(f'Refusing to stop unrecognized processes on ports {foreign}')
    stopped = []
    for info in state.values():
        for pid in info['pids']:
            try:
                os.kill(pid, signal.SIGTERM)
                stopped.append(pid)
            except ProcessLookupError:
                pass
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if not any(info['listening'] for info in ports().values()):
            return {'stopped': True, 'pids': stopped}
        time.sleep(0.25)
    raise RuntimeError('Services did not stop within 15 seconds; inspect the logs.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['ports', 'status', 'wait', 'stop'])
    parser.add_argument('--timeout', type=int, default=60)
    args = parser.parse_args()
    if args.action == 'ports':
        result = ports()
    elif args.action == 'stop':
        result = stop()
    else:
        deadline = time.monotonic() + args.timeout
        while True:
            result = status()
            if result['ready'] or args.action == 'status':
                break
            if time.monotonic() >= deadline:
                print(json.dumps(result), flush=True)
                raise SystemExit(1)
            time.sleep(0.5)
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    main()
