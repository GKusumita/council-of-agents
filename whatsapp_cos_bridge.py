#!/usr/bin/env python3
"""
Council of Agents — WhatsApp Gateway for CoS
Receives WhatsApp messages via the Hermes bridge and routes them through
the Chief of Staff agent.

This runs alongside the existing Hermes gateway. It reads messages from
the WhatsApp bridge's message queue and sends responses back.

Usage:
    python3 whatsapp_cos_bridge.py

Environment:
    WHATSAPP_BRIDGE_PORT  - Port of the Hermes WhatsApp bridge (default: 3000)
    COS_PROJECT_DIR       - Path to council-of-agents project (auto-detected)
"""

import sys
import os
import json
import time
import asyncio
import logging
import signal
import subprocess
from pathlib import Path
from datetime import datetime

# ── Configuration ──────────────────────────────────────────────
BRIDGE_PORT = int(os.environ.get("WHATSAPP_BRIDGE_PORT", "3000"))
PROJECT_DIR = Path(__file__).parent.resolve()
LOG_DIR = PROJECT_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_DIR / "whatsapp-cos-bridge.log"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("whatsapp-cos")

# ── CoS Integration ────────────────────────────────────────────
_cos_instance = None


def get_cos():
    """Initialize and return the ChiefOfStaff."""
    global _cos_instance
    if _cos_instance is None:
        sys.path.insert(0, str(PROJECT_DIR))
        os.chdir(PROJECT_DIR)
        from agents.cos.chief_of_staff import ChiefOfStaff

        config_dir = PROJECT_DIR / "config"
        _cos_instance = ChiefOfStaff(str(PROJECT_DIR), str(config_dir))
        log.info("Chief of Staff initialized")
    return _cos_instance


def process_via_cos(message_text, sender="whatsapp"):
    """Process a message through the CoS and return the response text."""
    try:
        cos = get_cos()
        result = cos.process_message(message_text)
        if isinstance(result, dict):
            status = result.get("status", "info")
            text = result.get("message", "")
            if status == "error":
                return f"Error: {text}"
            return text
        return str(result)
    except Exception as e:
        log.error(f"CoS processing error: {e}", exc_info=True)
        return f"Sorry, I encountered an error: {e}"


# ── WhatsApp Bridge Communication ──────────────────────────────
async def send_whatsapp_message(chat_id, text):
    """Send a message back via the Hermes WhatsApp bridge."""
    import aiohttp

    url = f"http://localhost:{BRIDGE_PORT}/send"
    payload = {"chat_id": chat_id, "text": text}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, timeout=30) as resp:
                if resp.status == 200:
                    log.info(f"Sent response to {chat_id}")
                else:
                    log.error(f"Bridge send failed: {resp.status}")
    except Exception as e:
        log.error(f"Bridge communication error: {e}")


async def poll_bridge_messages():
    """Poll the bridge for new messages."""
    import aiohttp

    url = f"http://localhost:{BRIDGE_PORT}/messages"
    while True:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=10) as resp:
                    if resp.status == 200:
                        messages = await resp.json()
                        for msg in messages:
                            await handle_message(msg)
        except asyncio.CancelledError:
            break
        except Exception as e:
            log.debug(f"Poll error (retrying): {e}")
        await asyncio.sleep(2)


async def handle_message(msg):
    """Handle a single incoming WhatsApp message."""
    chat_id = msg.get("chat_id", "")
    text = msg.get("text", "")
    sender = msg.get("sender", "unknown")

    if not text:
        return

    log.info(f"[{sender}] {text[:80]}")

    # Process through CoS
    response = await asyncio.get_event_loop().run_in_executor(
        None, process_via_cos, text, sender
    )

    log.info(f"[CoS] {response[:80]}")

    # Send response back
    if response:
        await send_whatsapp_message(chat_id, response)


# ── Alternative: Read from bridge stdin/stdout ─────────────────
def run_bridge_stdin_mode():
    """
    Alternative mode: reads JSON messages from stdin (piped from bridge).
    The Hermes bridge outputs messages as JSON lines.
    """
    log.info("WhatsApp-CoS bridge started (stdin mode)")
    log.info("Waiting for messages...")

    # Send a ready signal
    print(json.dumps({"status": "ready", "agent": "cos"}))
    sys.stdout.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        msg_type = msg.get("type", "")

        if msg_type == "message":
            chat_id = msg.get("chat_id", "")
            text = msg.get("body", msg.get("text", ""))
            sender = msg.get("from", "unknown")

            if not text:
                continue

            log.info(f"[{sender}] {text[:80]}")
            response = process_via_cos(text, sender)
            log.info(f"[CoS] {response[:80]}")

            # Output response as JSON for the bridge to pick up
            output = {
                "type": "reply",
                "chat_id": chat_id,
                "text": response,
            }
            print(json.dumps(output))
            sys.stdout.flush()

        elif msg_type == "ping":
            print(json.dumps({"type": "pong"}))
            sys.stdout.flush()


# ── Main ───────────────────────────────────────────────────────
async def main_async():
    """Main async entry point — polls the bridge for messages."""
    log.info("WhatsApp-CoS bridge starting (HTTP poll mode)")
    log.info(f"Bridge port: {BRIDGE_PORT}")
    log.info(f"Project dir: {PROJECT_DIR}")

    # Initialize CoS on startup
    get_cos()

    # Start polling
    try:
        await poll_bridge_messages()
    except KeyboardInterrupt:
        log.info("Shutting down...")


def main():
    """Entry point."""
    # Check if we're being piped (stdin mode) or running standalone
    if not sys.stdin.isatty():
        run_bridge_stdin_mode()
    else:
        # Check if aiohttp is available for HTTP mode
        try:
            import aiohttp
            asyncio.run(main_async())
        except ImportError:
            log.warning("aiohttp not installed. Falling back to stdin mode.")
            log.info("Install aiohttp for HTTP poll mode: pip install aiohttp")
            run_bridge_stdin_mode()


if __name__ == "__main__":
    main()
