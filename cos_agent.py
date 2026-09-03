#!/usr/bin/env python3
"""
Council of Agents — CoS Agent Script for Hermes Gateway
Called by the Hermes gateway to process WhatsApp (or any platform) messages
through the Chief of Staff agent.

Usage:
    python3 cos_agent.py "message text"

Returns the CoS response as JSON to stdout.
"""

import sys
import json
import os
from pathlib import Path

# Ensure we're in the project directory
PROJECT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(PROJECT_DIR))

os.chdir(PROJECT_DIR)


def get_cos():
    """Initialize and return the ChiefOfStaff singleton."""
    from agents.cos.chief_of_staff import ChiefOfStaff
    config_dir = PROJECT_DIR / "config"
    return ChiefOfStaff(str(PROJECT_DIR), str(config_dir))


# Cache the CoS instance across calls (the gateway may call this script multiple times)
_cos_instance = None


def process_message(message_text):
    """Process a message through the CoS and return the response."""
    global _cos_instance
    if _cos_instance is None:
        _cos_instance = get_cos()

    result = _cos_instance.process_message(message_text)

    if isinstance(result, dict):
        status = result.get("status", "info")
        text = result.get("message", "")
        if status == "error":
            return f"[ERROR] {text}"
        return text
    return str(result)


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"error": "No message provided"}))
        sys.exit(1)

    message = " ".join(sys.argv[1:])
    response = process_message(message)
    # Output as plain text (the gateway will send this back)
    print(response)


if __name__ == "__main__":
    main()
