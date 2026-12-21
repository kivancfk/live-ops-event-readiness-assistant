"""Local browser interface for interactive testing."""

import os

import streamlit as st

from agent import Agent, Turn
from prompts import VARIANTS
from providers import API_KEYS, DEFAULT_MODELS, Provider, ProviderError
from readiness import CHANGES, MORE_INFO, READY, verified_summary

PROVIDERS = {"ollama": "Ollama (local)", "openai": "OpenAI", "claude": "Claude"}
STATUS_COLORS = {READY: "green", CHANGES: "red", MORE_INFO: "orange"}
EXAMPLE = (
    "Review Meteor Convoy for 18 December 2026, 18:00 to 20:00 Istanbul time, "
    "with 30 gems per player and 50,000 eligible players."
)


def show_turn(turn: Turn):
    if turn.readiness:
        st.badge(turn.readiness, color=STATUS_COLORS[turn.readiness])
    summary = "" if turn.stopped or turn.audience_clarification else verified_summary(turn.tools)
    st.markdown(summary or turn.text)
    if summary:
        with st.expander("Model reply"):
            st.markdown(turn.text)
    if turn.tools:
        with st.expander("Tool trace"):
            for entry in turn.tools:
                st.code(entry["tool"], language=None)
                st.json({key: value for key, value in entry.items() if key != "tool"}, expanded=False)


def main():
    st.set_page_config(page_title="Live-Ops Event Readiness", page_icon="🎮", layout="centered")
    provider_options = ["ollama", "openai"]
    if os.environ.get(API_KEYS["claude"], "").strip():
        provider_options.append("claude")
    with st.sidebar:
        st.header("Chat settings")
        provider_name = st.selectbox("Provider", provider_options, format_func=PROVIDERS.get)
        model = st.text_input("Model ID", value=DEFAULT_MODELS[provider_name], key=f"model-{provider_name}")
        variant = st.selectbox("Prompt variant", VARIANTS, index=2)
        new_chat = st.button("New chat", use_container_width=True)
        st.caption("Changing settings starts a fresh conversation.")

    settings = (provider_name, model.strip(), variant)
    if new_chat or st.session_state.get("settings") != settings:
        st.session_state.settings = settings
        st.session_state.agent = None
        st.session_state.turns = []

    st.title("Live-Ops Event Readiness")
    st.caption("Review event timing and gem rewards using a fictional studio calendar.")
    if not st.session_state.turns:
        st.markdown("**Try a proposal**")
        st.code(EXAMPLE, language=None, wrap_lines=True)
    for user_text, turn in st.session_state.turns:
        with st.chat_message("user"):
            st.text(user_text)
        with st.chat_message("assistant"):
            show_turn(turn)

    message = st.chat_input("Describe an event or ask a follow-up")
    if not message or not message.strip():
        return
    with st.chat_message("user"):
        st.text(message)
    with st.chat_message("assistant"):
        try:
            if st.session_state.agent is None:
                st.session_state.agent = Agent(Provider(*settings[:2]), variant)
            with st.spinner("Reviewing the proposal…"):
                turn = st.session_state.agent.reply(message)
        except (ProviderError, ValueError) as exc:
            st.error(str(exc))
            return
        st.session_state.turns.append((message, turn))
        show_turn(turn)


if __name__ == "__main__":
    main()
