"""Local browser interface for interactive testing."""

import os

import streamlit as st

from agent import ASK_AUDIENCE, Agent, Turn
from prompts import VARIANTS
from providers import API_KEYS, DEFAULT_MODELS, Provider, ProviderError, ollama_models
from readiness import CHANGES, MORE_INFO, READY, verified_summary

PROVIDERS = {"ollama": "Ollama (local)", "openai": "OpenAI", "claude": "Claude"}
ASSISTANT_NAME = "Scout"
ASSISTANT_AVATAR = ":material/smart_toy:"
OPENAI_MODELS = {
    DEFAULT_MODELS["openai"]: "GPT-6 Luna",
    "gpt-5.4-mini": "GPT-5.4 mini",
    "gpt-4o-mini": "GPT-4o mini (legacy)",
}
STATUS_COLORS = {READY: "green", CHANGES: "red", MORE_INFO: "orange"}
EXAMPLE = (
    "Review Meteor Convoy for 18 December 2026, 18:00 to 20:00 Istanbul time, "
    "with 30 gems per player and 50,000 eligible players."
)


@st.cache_data(ttl=30, show_spinner=False)
def cached_ollama_models():
    return ollama_models()


def select_model(provider_name):
    default = DEFAULT_MODELS[provider_name]
    key = f"model-{provider_name}"
    if provider_name == "openai":
        return st.selectbox("Model", tuple(OPENAI_MODELS), key=key,
                            format_func=lambda model: OPENAI_MODELS.get(model, model), accept_new_options=True)
    if provider_name == "claude":
        return st.selectbox("Model", (default,), key=key, accept_new_options=True)

    try:
        models = cached_ollama_models()
        st.session_state.ollama_model_tags = models
        if not models:
            st.caption(f"Install a model in Ollama, for example `ollama pull {default}`.")
    except ProviderError as exc:
        st.caption(str(exc))
        models = st.session_state.get("ollama_model_tags", ())
    options = models or (default,)
    if st.session_state.get(key) not in options:
        st.session_state.pop(key, None)
    return st.selectbox("Model", options, index=options.index(default) if default in options else 0, key=key)


def show_turn(turn: Turn):
    st.markdown(f"**{ASSISTANT_NAME}**")
    # MORE_INFO also represents turns with no verdict in the benchmark.
    needs_audience = turn.audience_clarification or turn.text.strip() == ASK_AUDIENCE
    if turn.readiness in (READY, CHANGES) or (turn.readiness == MORE_INFO and needs_audience):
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
    st.set_page_config(page_title=f"{ASSISTANT_NAME} · Live-Ops Event Readiness", page_icon="🎮", layout="centered")
    provider_options = ["ollama", "openai"]
    if os.environ.get(API_KEYS["claude"], "").strip():
        provider_options.append("claude")
    with st.sidebar:
        st.header("Chat settings")
        provider_name = st.selectbox("Provider", provider_options, format_func=PROVIDERS.get)
        model = select_model(provider_name)
        variant = st.selectbox("Prompt variant", VARIANTS, index=2)
        new_chat = st.button("New chat", use_container_width=True)
        st.caption("Changing settings starts a fresh conversation.")

    settings = (provider_name, model.strip(), variant)
    if new_chat or st.session_state.get("settings") != settings:
        st.session_state.settings = settings
        st.session_state.agent = None
        st.session_state.turns = []

    st.title(ASSISTANT_NAME)
    st.caption("Your live-ops assistant for reviewing event timing and gem rewards.")
    if not st.session_state.turns:
        st.markdown("**Try a proposal**")
        st.code(EXAMPLE, language=None, wrap_lines=True)
    for user_text, turn in st.session_state.turns:
        with st.chat_message("user"):
            st.text(user_text)
        with st.chat_message(ASSISTANT_NAME, avatar=ASSISTANT_AVATAR):
            show_turn(turn)

    message = st.chat_input("Describe an event or ask a follow-up")
    if not message or not message.strip():
        return
    with st.chat_message("user"):
        st.text(message)
    with st.chat_message(ASSISTANT_NAME, avatar=ASSISTANT_AVATAR):
        try:
            if st.session_state.agent is None:
                st.session_state.agent = Agent(Provider(*settings[:2]), variant, assistant_name=ASSISTANT_NAME)
            with st.spinner("Reviewing the proposal…"):
                turn = st.session_state.agent.reply(message)
        except (ProviderError, ValueError) as exc:
            st.error(str(exc))
            return
        st.session_state.turns.append((message, turn))
        show_turn(turn)


if __name__ == "__main__":
    main()
