#!/usr/bin/env python3
"""
Council of Agents — CoS Bridge
Loads the ChiefOfStaff and processes a single message.
Called by the Hermes skill for every incoming message.

Usage:
    python3 cos_bridge.py "your message here"

Output: JSON with {"status": ..., "message": ...}
"""

import sys
import json
from pathlib import Path

# Ensure we can import from the project
PROJECT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(PROJECT_DIR))

from agents.cos.chief_of_staff import ChiefOfStaff


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"status": "error", "message": "No message provided"}))
        sys.exit(1)

    message = " ".join(sys.argv[1:])

    try:
        config_dir = PROJECT_DIR / "config"
        cos = ChiefOfStaff(str(PROJECT_DIR), str(config_dir))
        result = cos.process_message(message)

        if isinstance(result, dict):
            print(json.dumps(result))
        else:
            print(json.dumps({"status": "success", "message": str(result)}))
    except Exception as e:
        print(json.dumps({
            "status": "error",
            "message": f"CoS error: {e}"
        }))


if __name__ == "__main__":
    main()
