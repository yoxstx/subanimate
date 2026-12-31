"""Start SUBANIMATIONS.

    python run.py

Serves the site and the render API on http://127.0.0.1:4173
"""
from __future__ import annotations

import os
import sys
import threading
import webbrowser

from server import app as application
from server.config import HOST, PORT, PUBLIC_URL


def main() -> None:
    url = f"http://{HOST}:{PORT}/"
    print("SUBANIMATIONS")
    print(f"  site:  {url}")
    print(f"  api:   {url}api/health")
    print(f"  ffmpeg: {application.render_mod.FFMPEG}")
    if os.environ.get("SUBANIMATIONS_OPEN", "1") == "1":
        threading.Timer(1.4, lambda: webbrowser.open(url)).start()
    application.app.run(host=HOST, port=PORT, debug=False, threaded=True, use_reloader=False)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(0)
