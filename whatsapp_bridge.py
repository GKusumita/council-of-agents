#!/usr/bin/env python3
"""
Council of Agents — WhatsApp Bridge
Connects to the Hermes WhatsApp bridge and routes messages through the CoS.

This replaces the default Hermes gateway's WhatsApp adapter.
Run this INSTEAD of the default gateway for WhatsApp.

Usage:
    python3 whatsapp_bridge.py

The bridge connects to the existing Node.js WhatsApp bridge at localhost:3000.
"""

import sys
import os
import json
import time
import asyncio
import logging
import signal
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
        logging.FileHandler(LOG_DIR / "whatsapp-cos.log"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("whatsapp-cos")

# Track processed messages to avoid duplicates
processed_ids = set()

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


def process_via_cos(message_text):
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
async def bridge_request(method, path, data=None):
    """Make a request to the WhatsApp bridge."""
    import aiohttp

    url = f"http://localhost:{BRIDGE_PORT}{path}"
    try:
        async with aiohttp.ClientSession() as session:
            if method == "GET":
                async with session.get(url, timeout=30) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    return None
            elif method == "POST":
                async with session.post(url, json=data, timeout=30) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    return None
    except Exception as e:
        log.error(f"Bridge request error: {e}")
        return None


async def send_reply(chat_id, text):
    """Send a reply via the WhatsApp bridge."""
    result = await bridge_request("POST", "/send", {
        "chatId": chat_id,
        "message": text,
    })
    if result:
        log.info(f"Sent reply to {chat_id}: {text[:60]}...")
    else:
        log.error(f"Failed to send reply to {chat_id}")


async def handle_incoming_message(msg):
    """Process a single incoming message through the CoS."""
    msg_id = msg.get("messageId", msg.get("id", ""))
    chat_id = msg.get("chatId", msg.get("chat_id", ""))
    text = msg.get("body", msg.get("text", msg.get("content", "")))
    sender = msg.get("senderName", msg.get("senderId", msg.get("from", "unknown")))

    # Skip duplicates
    if msg_id and msg_id in processed_ids:
        return
    if msg_id:
        processed_ids.add(msg_id)
        # Keep set from growing too large
        if len(processed_ids) > 1000:
            processed_ids.clear()

    # Skip empty messages and non-text
    if not text or not text.strip():
        return

    # Skip group messages (optional — remove if you want group responses)
    if msg.get("isGroup", False):
        return

    log.info(f"[{sender}] {text[:80]}")

    # Process through CoS
    loop = asyncio.get_event_loop()
    response = await loop.run_in_executor(None, process_via_cos, text.strip())

    log.info(f"[CoS] {response[:80]}")

    # Send response back
    if response:
        await send_reply(chat_id, response)


async def poll_messages():
    """Poll the bridge for new messages."""
    while True:
        try:
            messages = await bridge_request("GET", "/messages")
            if messages:
                if isinstance(messages, list):
                    for msg in messages:
                        await handle_incoming_message(msg)
                elif isinstance(messages, dict):
                    # Single message or wrapped response
                    if "messages" in messages:
                        for msg in messages["messages"]:
                            await handle_incoming_message(msg)
                    else:
                        await handle_incoming_message(messages)
        except asyncio.CancelledError:
            break
        except Exception as e:
            log.error(f"Poll error: {e}")
        await asyncio.sleep(2)


async def health_check():
    """Check bridge health periodically."""
    while True:
        try:
            result = await bridge_request("GET", "/health")
            if result:
                log.debug(f"Bridge health: {result.get('status', 'ok')}")
            else:
                log.warning("Bridge health check failed")
        except Exception as e:
            log.warning(f"Bridge unreachable: {e}")
        await asyncio.sleep(30)


async def main():
    """Main entry point."""
    log.info("=" * 50)
    log.info("Council of Agents — WhatsApp Bridge")
    log.info("=" * 50)
    log.info(f"Bridge port: {BRIDGE_PORT}")
    log.info(f"Project dir: {PROJECT_DIR}")

    # Initialize CoS
    get_cos()

    # Verify bridge is reachable
    health = await bridge_request("GET", "/health")
    if health:
        log.info(f"Bridge connected: {health.get('status', 'ok')}")
    else:
        log.error("Cannot reach WhatsApp bridge! Is it running?")
        log.error(f"Expected at: http://localhost:{BRIDGE_PORT}")
        sys.exit(1)

    # Start polling and health check
    try:
        await asyncio.gather(
            poll_messages(),
            health_check(),
        )
    except KeyboardInterrupt:
        log.info("Shutting down...")


def run():
    """Entry point with signal handling."""
    loop = asyncio.new_event_loop()

    def shutdown(sig, frame):
        log.info(f"Received signal {sig}, shutting down...")
        loop.call_soon_threadsafe(loop.stop)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        loop.run_until_complete(main())
    finally:
        loop.close()


if __name__ == "__main__":
    run()
