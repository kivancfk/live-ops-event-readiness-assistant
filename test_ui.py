"""Exercise Scout's chat badges and model selectors without provider credentials."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from agent import ASK_AUDIENCE
from providers import Provider
from readiness import CHANGES, MORE_INFO
from test_readiness import openai_reply
from ui import EXAMPLE


class ChatUITests(unittest.TestCase):
    def setUp(self):
        st.cache_data.clear()
        self.addCleanup(st.cache_data.clear)
        self.app = AppTest.from_file(str(Path(__file__).with_name("ui.py")))

    @patch("providers.ollama_models", return_value=("qwen2.5:1.5b-instruct",))
    def test_greetings_have_no_badge_and_review_status_still_appears(self, _models):
        replies = [
            openai_reply(text="Hello, I'm Scout."),
            openai_reply(text="I review event timing and gem rewards."),
            openai_reply(text=ASK_AUDIENCE),
            openai_reply(tool="review_proposal", arguments={
                "event_name": "Meteor Convoy",
                "start": "2026-12-18T18:00+03:00",
                "end": "2026-12-18T20:00+03:00",
                "gems_per_player": 30,
                "eligible_players": 50000,
            }),
            openai_reply(text="The proposal needs changes."),
        ]
        with patch.object(Provider, "_post", side_effect=replies) as post:
            self.app.run()
            self.app.chat_input[0].set_value("Hello").run()
            self.app.chat_input[0].set_value("How can you help me?").run()
            self.assertFalse(self.app.exception)
            chat_markdown = [element.value for element in self.app.markdown]
            self.assertIn("**Scout**", chat_markdown)
            self.assertFalse(any(MORE_INFO in value for value in chat_markdown))
            self.assertIn("Scout", post.call_args.args[0]["messages"][0]["content"])

            proposal_without_count = EXAMPLE.removesuffix(" and 50,000 eligible players.") + "."
            self.app.chat_input[0].set_value(proposal_without_count).run()
            self.assertTrue(any(MORE_INFO in element.value for element in self.app.markdown))
            self.app.chat_input[0].set_value("50000").run()
            self.assertTrue(any(CHANGES in element.value for element in self.app.markdown))

    @patch("providers.ollama_models", return_value=("llama3.2:latest", "qwen2.5:1.5b-instruct"))
    def test_model_choices_reach_the_provider(self, _models):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture"}):
            self.app.run()
            local = self.app.selectbox(key="model-ollama")
            self.assertEqual(local.options, ["llama3.2:latest", "qwen2.5:1.5b-instruct"])
            self.assertEqual(local.value, "qwen2.5:1.5b-instruct")
            self.app.selectbox[0].select("openai").run()
            cloud = self.app.selectbox(key="model-openai")
            self.assertEqual(cloud.value, "gpt-6-luna")
            cloud.select("gpt-5.4-mini").run()
            with patch.object(Provider, "_post", return_value=openai_reply(text="Hello.")) as post:
                self.app.chat_input[0].set_value("Hello").run()
            self.assertFalse(self.app.exception)
            self.assertEqual(post.call_args.args[0]["model"], "gpt-5.4-mini")
            self.assertEqual(post.call_args.args[0]["reasoning_effort"], "none")
