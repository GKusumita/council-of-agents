"""Read-only runtime checks and safe path output for the Windows launcher."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import argparse
import json
from core.runtime_paths import RuntimePaths
from test_prompt_integrity import test_agent_configuration_is_unchanged

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--paths",action="store_true")
    args=parser.parse_args()
    paths=RuntimePaths(Path(__file__).resolve().parent.parent)
    if not args.paths:
        test_agent_configuration_is_unchanged()
        import yaml, fastapi, uvicorn, reportlab
        if sys.version_info < (3,11):
            raise SystemExit("Python 3.11+ required")
    print(json.dumps({"root":str(paths.root),"logs":str(paths.logs),"database":str(paths.database)}))
