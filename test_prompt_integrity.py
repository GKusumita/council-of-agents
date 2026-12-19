"""Prevent accidental edits to the agreed agent configuration and prompts."""

import hashlib
from pathlib import Path


EXPECTED_AGENTS_CONFIG_SHA256 = "e6aa536311bc1eddbf4334dd34c8fd0cf3c42545ca99d030cde9f6e8331cf99c"


def test_agent_configuration_is_unchanged():
    config = Path(__file__).parent / "config" / "agents.yaml"
    actual = hashlib.sha256(config.read_bytes()).hexdigest()
    assert actual == EXPECTED_AGENTS_CONFIG_SHA256, "Agent configuration or system prompts changed."
