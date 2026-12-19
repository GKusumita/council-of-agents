"""Compatibility runner: every live call has a task-wide budget and typed errors."""
import json
from pathlib import Path
from core.provider import OpenRouter, ProviderError
from core.state import uid, now

class AgentRunner:
    def __init__(self, config_dir, settings_path=None):
        self.config_dir = Path(config_dir).resolve()
        self.provider = OpenRouter(self.config_dir.parent)
        self.client = self.provider if self.provider.key else None
        self.agents_config = {"agents": self.provider.agents}
        self.settings = {}

    def get_agent_config(self, agent_id):
        return self.provider.agents.get(agent_id, {})

    def get_model(self, agent_id):
        return self.get_agent_config(agent_id)["model"]

    def get_system_prompt(self, agent_id):
        return self.get_agent_config(agent_id)["system_prompt"]

    def _conversation_job(self):
        job_id=uid()
        with self.provider.state.transaction() as db:
            db.execute("INSERT INTO jobs(id,operation_id,project_id,state,payload,created) VALUES(?,?,?,?,?,?)",
                       (job_id,job_id,"conversation","conversation","{}",now()))
        return job_id

    def _end_conversation(self,job_id,success):
        with self.provider.state.transaction() as db:
            db.execute("UPDATE jobs SET state=? WHERE id=?",("answered" if success else "failed",job_id))

    def run_agent(self, agent_id, user_message, context=None, conversation_history=None, max_tokens=4096):
        if not self.client:
            raise ProviderError("No OpenRouter API key configured")
        context = context or {}
        job_id = context.get("job_id")
        standalone = not job_id
        if standalone:
            job_id = self._conversation_job()
        messages = []
        if context:
            messages.append({"role": "user", "content": "Context data: " + json.dumps(context)})
        for message in conversation_history or []:
            messages.append({"role": "assistant" if message.get("from") == agent_id else "user",
                             "content": str(message.get("content", ""))})
        messages.append({"role": "user", "content": user_message})
        success=False
        try:
            response=self.provider.complete(job_id, agent_id, messages, max_tokens)
            success=True
            return response
        finally:
            if standalone:
                self._end_conversation(job_id,success)

    def run_agent_structured(self, agent_id, user_message, output_format, context=None, conversation_history=None):
        context = context or {}
        if not context.get("job_id"):
            raise ProviderError("Structured work requires a durable task")
        return self.provider.complete(context["job_id"], agent_id,
            [{"role": "user", "content": user_message + "\nReturn JSON: " + str(output_format)}], structured=True)

    def run_parallel_agents(self, agent_ids, user_message, context=None):
        from concurrent.futures import ThreadPoolExecutor
        if not agent_ids:
            return {}
        context=dict(context or {})
        standalone=not context.get("job_id")
        if standalone:
            context["job_id"]=self._conversation_job()
        success=False
        try:
            with ThreadPoolExecutor(max_workers=min(2, len(agent_ids))) as pool:
                futures = {a: pool.submit(self.run_agent, a, user_message, context) for a in agent_ids}
                result={a: f.result() for a, f in futures.items()}
            success=True
            return result
        finally:
            if standalone:
                self._end_conversation(context["job_id"],success)

    def multi_turn_conversation(self, agent_id, turns, context=None):
        context=dict(context or {})
        standalone=not context.get("job_id")
        if standalone:
            context["job_id"]=self._conversation_job()
        history, results = [], []
        success=False
        try:
            for turn in turns:
                response = self.run_agent(agent_id, turn, context, history)
                history.extend([{"from":"user", "content":turn}, {"from":agent_id, "content":response}])
                results.append((turn, response))
            success=True
            return results
        finally:
            if standalone:
                self._end_conversation(context["job_id"],success)

    def test_connection(self):
        return bool(self.client), "Configured; use an explicitly budgeted task to test live connectivity"
