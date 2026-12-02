"""Regulatory Intelligence monitoring UI (Streamlit, read-only). Run: python -m dashboard"""

import streamlit as st

st.set_page_config(page_title="Regulatory Intelligence", page_icon="📡", layout="wide")

from dashboard import pages  # noqa: E402  (page config must be the first Streamlit call)

navigation = st.navigation(
    {
        "Monitorización": [
            st.Page(pages.overview, title="Resumen", icon="📡", default=True),
            st.Page(pages.executions, title="Evaluaciones", icon="🧭", url_path="executions"),
            pages.TRACE_PAGE,
            st.Page(pages.llm, title="LLM", icon="🧠", url_path="llm"),
        ],
        "Servicios": [
            st.Page(pages.ingestion, title="Ingesta", icon="📥", url_path="ingestion"),
            st.Page(pages.browser, title="Navegador", icon="🌐", url_path="browser"),
            st.Page(pages.documents, title="Documentos", icon="📄", url_path="documents"),
        ],
        "Operación": [
            st.Page(pages.metrics, title="Métricas", icon="📈", url_path="metrics"),
            st.Page(pages.operations, title="Alertas y colas", icon="🚨", url_path="operations"),
        ],
    }
)
navigation.run()
