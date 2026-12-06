"""One-command launcher for TenderFlow — starts the web tool and opens it in your browser."""

from __future__ import annotations

import os
import threading
import time
import webbrowser

import uvicorn


def _open_browser(url: str) -> None:
    time.sleep(1.2)
    webbrowser.open(url)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    url = f"http://127.0.0.1:{port}"
    print(f"Starting TenderFlow at {url} ...")
    print("Keep this window open while using TenderFlow. Press Ctrl+C to stop.")
    threading.Thread(target=_open_browser, args=(url,), daemon=True).start()
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, reload=False)
