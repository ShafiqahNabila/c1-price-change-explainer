"""Start the system: pick a free port on 127.0.0.1, open the browser, serve until the
window is closed (Ctrl+C). This is the program the Windows shortcut runs."""
from __future__ import annotations

import logging
import socket
import sys
import threading
import webbrowser

from werkzeug.serving import make_server

from .app import create_app

PREFERRED_PORT = 8765


def free_port(preferred: int = PREFERRED_PORT) -> int:
    for port in [preferred] + list(range(preferred + 1, preferred + 50)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    port = free_port()
    server = make_server("127.0.0.1", port, create_app(), threaded=True)
    url = f"http://127.0.0.1:{port}/"
    print("=" * 60)
    print(" Price change explainer is running at", url)
    print(" Close this window (or press Ctrl+C) to stop it.")
    print("=" * 60)
    if "--no-browser" not in argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
