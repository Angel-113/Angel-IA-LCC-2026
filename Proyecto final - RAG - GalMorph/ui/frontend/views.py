"""Render the research and corpus interfaces using native Streamlit widgets."""

from pathlib import PurePath
from typing import cast

import streamlit as st

from contracts.schemas import (
    ALLOWED_EXTENSIONS,
    MAX_QUESTION_LENGTH,
    MAX_UPLOAD_BYTES,
    MAX_UPLOAD_FILES,
    Category,
    Turn,
)
from ui.frontend.gateway import GatewayError, RagGateway
from ui.frontend.state import AppState, submit_pending

CATEGORY_LABELS = {
    "C1": "Foundational information",
    "C2": "Basic theories",
    "C3": "Advanced theories",
    "C4": "Research domains and infrastructure",
    "C5": "Frontier of knowledge",
}
REASON_LABELS = {
    "out_of_domain": "Outside the corpus domain",
    "insufficient_evidence": "Insufficient documentary evidence",
}


def render_sidebar(state: AppState, gateway: RagGateway) -> tuple[str, int]:
    """Render navigation and explicit history controls."""
    with st.sidebar:
        st.header("GalMorph")
        page = st.radio("Workspace", ("Research", "Corpus"))
        st.divider()
        top_k = st.slider("Initial retrieval limit (top-k)", 1, 20, 5)
        st.caption("The backend may apply stricter resource limits.")
        pending = state.pending is not None
        if st.button("New conversation", disabled=pending):
            state.new_chat()
            st.rerun()
        refresh = st.button("Refresh conversations", disabled=pending)
        if state.conversations is None or refresh:
            try:
                state.conversations = gateway.conversations().items
            except GatewayError as exc:
                st.error(str(exc))
                # Prevent repeated calls on unrelated widget reruns.
                if state.conversations is None:
                    state.conversations = []
        choices = {
            item.conversation_id: item.title for item in state.conversations or []
        }
        if choices:
            selected = st.selectbox(
                "Saved conversations",
                list(choices),
                format_func=lambda identifier: choices[identifier],
                disabled=pending,
            )
            if st.button("Open conversation", disabled=pending):
                try:
                    state.open_chat(gateway.conversation(selected))
                except GatewayError as exc:
                    st.error(str(exc))
                else:
                    st.rerun()
        st.caption(f"Active conversation: {str(state.conversation_id)[:8]}")
    return page, top_k


def render_turn(turn: Turn) -> None:
    """Display an answer or abstention with its source provenance."""
    with st.chat_message("user"):
        st.text(turn.question)
    with st.chat_message("assistant"):
        if turn.status == "abstained":
            st.warning(REASON_LABELS[turn.reason])
        st.markdown(turn.answer, unsafe_allow_html=False)
        if turn.citations:
            with st.expander(f"Sources ({len(turn.citations)})"):
                for source in turn.citations:
                    page = f" · PDF page {source.page}" if source.page else ""
                    st.text(f"[{source.number}] {source.filename}{page}")
                    st.caption(f"Chunk: {source.chunk_id}")
                    st.text(source.excerpt)
        if turn.metrics:
            metrics = turn.metrics
            st.caption(
                f"Backend: {metrics.latency_ms:,} ms · "
                f"{metrics.retrieved_chunks} chunks · "
                f"{metrics.retrieval_attempts} retrieval attempts"
            )


def render_research(state: AppState, gateway: RagGateway, top_k: int) -> None:
    """Render history and submit only explicit user actions."""
    st.title("Research assistant")
    st.caption("Galaxy morphology, structure, formation and evolution.")
    if not state.turns and state.pending is None:
        st.info("Ask a question about the indexed scientific literature.")
    for turn in state.turns:
        render_turn(turn)

    if state.pending is not None:
        with st.chat_message("user"):
            st.text(state.pending.question)
        st.error(state.query_error or "Query pending.")
        st.caption("Retry preserves the request ID. The server may have completed it.")
        if st.button("Retry pending query"):
            with st.spinner("Contacting the research service..."):
                submit_pending(state, gateway)
            st.rerun()
        if st.button("Abandon pending query and start a new conversation"):
            state.new_chat()
            st.rerun()

    question = st.chat_input(
        "Ask about the scientific corpus",
        max_chars=MAX_QUESTION_LENGTH,
        disabled=state.pending is not None,
    )
    if question is not None:
        if not question.strip():
            st.warning("Enter a non-empty question.")
            return
        state.prepare_query(question, top_k)
        with st.chat_message("user"):
            st.text(question)
        with st.spinner("Retrieving and validating evidence..."):
            submit_pending(state, gateway)
        st.rerun()


def render_corpus(state: AppState, gateway: RagGateway, demo: bool) -> None:
    """Upload documents on demand and display an explicit corpus snapshot."""
    st.title("Scientific corpus")
    if demo:
        st.caption("Demo uploads are simulated; no text is parsed or indexed.")
    with st.form("upload_form", clear_on_submit=False):
        files = st.file_uploader(
            "Select PDF, TXT or Markdown documents",
            type=list(ALLOWED_EXTENSIONS),
            accept_multiple_files=True,
        )
        selected = st.selectbox(
            "Knowledge category",
            ("Unclassified", *CATEGORY_LABELS),
            format_func=lambda key: CATEGORY_LABELS.get(key, key),
        )
        submitted = st.form_submit_button("Index selected documents")
    if submitted:
        if not files or len(files) > MAX_UPLOAD_FILES:
            st.warning(f"Select between 1 and {MAX_UPLOAD_FILES} files.")
        else:
            category = None if selected == "Unclassified" else cast(Category, selected)
            for file in files:
                suffix = PurePath(file.name).suffix.lower().lstrip(".")
                if (
                    suffix not in ALLOWED_EXTENSIONS
                    or not 0 < file.size <= MAX_UPLOAD_BYTES
                ):
                    st.error(f"Invalid file type or size: {file.name}")
                    continue
                try:
                    with st.spinner(f"Processing {file.name}..."):
                        result = gateway.upload(
                            file.name,
                            file,
                            file.type or "application/octet-stream",
                            category,
                        )
                except GatewayError as exc:
                    st.error(f"{file.name}: {exc}")
                else:
                    st.success(
                        f"{file.name}: {result.status} · "
                        f"{result.document.chunk_count} chunks"
                    )
            state.documents = None
            state.documents_error = None

    refresh = st.button("Refresh corpus")
    if refresh or (state.documents is None and state.documents_error is None):
        try:
            state.documents = gateway.documents()
        except GatewayError as exc:
            state.documents_error = str(exc)
        else:
            state.documents_error = None
    if state.documents_error:
        st.error(state.documents_error)
        st.caption("Refresh the corpus to try again; any displayed data may be stale.")
    snapshot = state.documents
    if snapshot is None:
        return
    st.metric("Indexed documents", snapshot.total)
    st.caption(f"Showing {len(snapshot.items)} most recently indexed documents.")
    if snapshot.items:
        st.dataframe(
            [
                {
                    "File": doc.filename,
                    "Category": doc.category or "—",
                    "Chunks": doc.chunk_count,
                    "Indexed (UTC)": doc.indexed_at.isoformat(),
                }
                for doc in snapshot.items
            ],
            hide_index=True,
        )
    else:
        st.info("No documents have been indexed.")
