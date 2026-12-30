import unittest

from issa.adapters.selection_worker import DryRunLLMClient, build_llm_client
from issa.application.haiku_generation import generate_haiku
from issa.domain.strategy_config import (
    HAIKU_PER_AGENT,
    POET_IDS,
    build_exp01_strategy_config,
)


class SelectionWorkerTest(unittest.TestCase):
    def test_dry_run_uses_shared_configuration_and_templates(self):
        config = build_exp01_strategy_config()
        self.assertEqual(config.agents, len(POET_IDS))
        client = build_llm_client("OpenAI", "offline", dry_run=True)
        self.assertIsInstance(client, DryRunLLMClient)
        poems = generate_haiku(client, count=HAIKU_PER_AGENT, theme="冬の風")
        self.assertEqual(len(poems), 4)
        self.assertEqual(client.get_last_call_info()["usage"]["input_tokens"], 0)
