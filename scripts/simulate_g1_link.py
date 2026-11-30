"""Rehearse reading robot status over a local network connection.

Run with Python 3.10. A temporary HTTP device stands in for the robot on
loopback. This models connection and status checks, not Unitree DDS or motion.
"""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from threading import Thread
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


class MockG1(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/status':
            self.send_error(404)
            return
        payload = json.dumps({'device': 'G1-mock', 'mode': 'standby'}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        pass


def read_status(url):
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(url, timeout=2) as response:
            return json.load(response)
    except (URLError, TimeoutError):
        return None


def main():
    with HTTPServer(('127.0.0.1', 0), MockG1, bind_and_activate=False) as device:
        device.server_bind()
        url = f'http://127.0.0.1:{device.server_port}/status'

        # Keep the port reserved without listening to represent a disconnected peer.
        before = read_status(url)
        device.server_activate()
        server = Thread(target=device.serve_forever, daemon=True)
        server.start()
        try:
            connected = read_status(url)
        finally:
            device.shutdown()
            server.join()

    after = read_status(url)
    expected = {'device': 'G1-mock', 'mode': 'standby'}
    print(json.dumps({'before_connection': before, 'connected': connected,
                      'after_disconnection': after}, indent=2))
    return 0 if before is None and connected == expected and after is None else 1


if __name__ == '__main__':
    raise SystemExit(main())
