"""Local application entrypoint; imports do not launch workers."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dashboard.api import create_app
app = create_app(Path(__file__).resolve().parent.parent)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv)>1 else 8080)
