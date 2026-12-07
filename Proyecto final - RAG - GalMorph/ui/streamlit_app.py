"""Compose the Streamlit application and select its service adapter."""

import httpx
import streamlit as st

from ui.frontend.config import load_settings
from ui.frontend.demo import DemoGateway
from ui.frontend.gateway import HttpGateway, RagGateway
from ui.frontend.state import AppState
from ui.frontend.views import render_corpus, render_research, render_sidebar


def render_app(state: AppState, gateway: RagGateway, demo: bool) -> None:
    """Render a workspace without coupling it to the selected adapter."""
    if demo:
        st.warning("DEMO MODE — synthetic data, no real RAG or AI calls.")
        st.caption("Try: demo answer · demo outside · any other question")
    page, top_k = render_sidebar(state, gateway)
    if page == "Research":
        render_research(state, gateway, top_k)
    else:
        render_corpus(state, gateway, demo)


def main() -> None:
    """Initialize session state and render one Streamlit script run."""
    st.set_page_config(page_title="GalMorph", layout="wide")
    try:
        settings = load_settings()
    except ValueError as exc:
        st.error(f"Invalid configuration: {exc}")
        return
    identity = (settings.mode, settings.api_url)
    if st.session_state.get("service_identity") != identity:
        st.session_state.service_identity = identity
        st.session_state.app_state = AppState()
        if settings.mode == "demo":
            st.session_state.demo_gateway = DemoGateway()
    state = st.session_state.app_state
    if settings.mode == "demo":
        render_app(state, st.session_state.demo_gateway, demo=True)
    else:
        # Per-run pooling: no shared cookies or unclosed session-owned sockets.
        with httpx.Client(
            base_url=settings.api_url,
            timeout=httpx.Timeout(settings.read_timeout, connect=5, pool=5),
            follow_redirects=False,
        ) as client:
            render_app(state, HttpGateway(client), demo=False)


if __name__ == "__main__":
    main()
