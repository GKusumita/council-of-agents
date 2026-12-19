"""Local server with a checked stop-file shutdown protocol for the launcher."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import argparse
import os
import threading
import time
import uvicorn
from core.runtime_paths import RuntimePaths
from dashboard.app import app

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    paths = RuntimePaths(Path(__file__).resolve().parent.parent)
    paths.create()
    stopfile = paths.root / ("stop-" + str(os.getpid()))
    stopfile.unlink(missing_ok=True)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="warning",
                                          timeout_graceful_shutdown=105))
    def monitor():
        while not server.should_exit:
            if stopfile.exists():
                # End browser event streams so an open dashboard cannot delay graceful shutdown.
                app.state.stopping = True
                server.should_exit = True
                return
            time.sleep(0.25)
    threading.Thread(target=monitor, daemon=True).start()
    server.run()
    stopfile.unlink(missing_ok=True)
