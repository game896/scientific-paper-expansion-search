"""Start the search site on http://127.0.0.1:<WEB_PORT> and open it in the browser.

Run: python -m web   (or double-click web.bat). Do not run it while a collection run is writing to the database.
"""

import logging
import sys
import threading
import webbrowser

import uvicorn

from conference import ConferenceError
from config import SeedError, SettingsError, load_seed, load_settings
from store import StoreError
from web import create_web_app


def main() -> int:
    try:
        settings = load_settings()
        app = create_web_app(settings, load_seed(settings.seed_path))
    except (SettingsError, SeedError, ConferenceError, StoreError) as exc:
        print(exc)
        return 1
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    url = f"http://127.0.0.1:{settings.web_port}"
    print(f"Search site: {url}  (close this window to stop)")
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=settings.web_port, log_level="warning")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
