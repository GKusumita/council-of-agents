"""
Council of Agents — Agent Runner
Spawns AI agents with system prompts and handles conversations.
"""

import json
import os
import time
from pathlib import Path

import openai
import yaml


class AgentRunner:
    """Runs agent conversations using OpenRouter API."""

    def __init__(self, config_dir, settings_path=None):
        self.config_dir = Path(config_dir).resolve()
        self.settings_path = settings_path or (self.config_dir / "settings.yaml")
        self.agents_config = None
        self.settings = None
        self.client = None
        self._load_config()
        self._init_client()

    def _load_config(self):
        """Load agent and settings configuration."""
        agents_path = self.config_dir / "agents.yaml"
        with open(agents_path) as f:
            self.agents_config = yaml.safe_load(f)

        if self.settings_path.exists():
            with open(self.settings_path) as f:
                self.settings = yaml.safe_load(f)

    def _init_client(self):
        """Initialize OpenRouter API client."""
        api_key = os.environ.get("OPENROUTER_API_KEY", "")

        # Try settings file if env var not set
        if not api_key and self.settings:
            api_key = self.settings.get("api", {}).get("openrouter", {}).get("key", "")

        if not api_key or api_key == "YOUR_OPENROUTER_API_KEY":
            print("WARNING: No OpenRouter API key found!")
            print("Set OPENROUTER_API_KEY environment variable or update config/settings.yaml")
            self.client = None
            return

        base_url = "https://openrouter.ai/api/v1"
        if self.settings:
            base_url = self.settings.get("api", {}).get("openrouter", {}).get(
                "base_url", base_url)

        self.client = openai.OpenAI(
            api_key=api_key,
            base_url=base_url
        )

    def get_agent_config(self, agent_id):
        """Get configuration for a specific agent."""
        return self.agents_config.get("agents", {}).get(agent_id, {})

    def get_model(self, agent_id):
        """Get the model for a specific agent."""
        agent_config = self.get_agent_config(agent_id)
        return agent_config.get("model", "anthropic/claude-sonnet-4")

    def get_system_prompt(self, agent_id):
        """Get the system prompt for a specific agent."""
        agent_config = self.get_agent_config(agent_id)
        return agent_config.get("system_prompt", f"You are {agent_id}.")

    def run_agent(self, agent_id, user_message, context=None,
                  conversation_history=None, max_tokens=4096):
        """
        Run a single agent with a user message.

        Args:
            agent_id: The agent to run
            user_message: The message/task for the agent
            context: Additional context to inject
            conversation_history: Previous messages in the conversation
            max_tokens: Max response tokens

        Returns:
            The agent's response text
        """
        if not self.client:
            return "ERROR: No API client configured. Set OPENROUTER_API_KEY."

        system_prompt = self.get_system_prompt(agent_id)
        model = self.get_model(agent_id)

        # Build context injection
        context_text = ""
        if context:
            context_text = f"\n\n--- CURRENT CONTEXT ---\n{json.dumps(context, indent=2)}\n--- END CONTEXT ---\n"

        # Build messages
        messages = [{"role": "system", "content": system_prompt + context_text}]

        if conversation_history:
            for msg in conversation_history:
                role = "user" if msg.get("from") != agent_id else "assistant"
                content = msg.get("content", "")
                if isinstance(content, dict):
                    content = json.dumps(content, indent=2)
                messages.append({"role": role, "content": content})

        messages.append({"role": "user", "content": user_message})

        try:
            response = self.client.chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=0.7
            )
            return response.choices[0].message.content
        except Exception as e:
            return f"ERROR: Agent {agent_id} failed: {str(e)}"

    def run_agent_structured(self, agent_id, user_message, output_format,
                             context=None, conversation_history=None):
        """
        Run an agent and request structured output (JSON).

        Args:
            agent_id: The agent to run
            user_message: The message/task
            output_format: Description of expected JSON format
            context: Additional context
            conversation_history: Previous messages

        Returns:
            Parsed JSON response
        """
        format_instruction = f"\n\nYou MUST respond with valid JSON in this format:\n{output_format}\n\nRespond ONLY with the JSON, no other text."

        response = self.run_agent(
            agent_id,
            user_message + format_instruction,
            context,
            conversation_history
        )

        # Try to extract JSON from response
        try:
            # Try direct parse
            return json.loads(response)
        except json.JSONDecodeError:
            # Try to find JSON in the response
            start = response.find("{")
            end = response.rfind("}")
            if start != -1 and end != -1:
                try:
                    return json.loads(response[start:end + 1])
                except json.JSONDecodeError:
                    pass
            # Try array format
            start = response.find("[")
            end = response.rfind("]")
            if start != -1 and end != -1:
                try:
                    return json.loads(response[start:end + 1])
                except json.JSONDecodeError:
                    pass

        return {"raw_response": response, "parse_error": True}

    def run_parallel_agents(self, agent_ids, user_message, context=None):
        """
        Run multiple agents in parallel with the same message.

        Args:
            agent_ids: List of agent IDs to run
            user_message: The same message for all agents
            context: Shared context

        Returns:
            Dict mapping agent_id to response
        """
        results = {}
        for agent_id in agent_ids:
            print(f"  Running {agent_id}...")
            response = self.run_agent(agent_id, user_message, context)
            results[agent_id] = response
            # Small delay to avoid rate limiting
            time.sleep(0.5)
        return results

    def multi_turn_conversation(self, agent_id, turns, context=None):
        """
        Run a multi-turn conversation with an agent.

        Args:
            agent_id: The agent to converse with
            turns: List of user messages (each is one turn)
            context: Shared context

        Returns:
            List of (user_msg, assistant_response) tuples
        """
        history = []
        results = []

        for turn in turns:
            response = self.run_agent(agent_id, turn, context, history)
            history.append({"from": "user", "to": agent_id, "content": turn})
            history.append({"from": agent_id, "to": "user", "content": response})
            results.append((turn, response))

        return results

    def test_connection(self):
        """Test if the API connection works."""
        if not self.client:
            return False, "No API client configured"

        try:
            response = self.client.chat.completions.create(
                model="anthropic/claude-sonnet-4",
                messages=[{"role": "user", "content": "Say hello in one word."}],
                max_tokens=10
            )
            return True, response.choices[0].message.content
        except Exception as e:
            return False, str(e)
