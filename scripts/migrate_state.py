"""Run while the legacy launcher/workers are stopped."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.migration import migrate
if __name__ == "__main__":
    report = migrate(Path(__file__).resolve().parent.parent)
    print(json.dumps({k:v for k,v in report.items() if k != "files"}, indent=2))
