"""Dashboard pages (read-only). Navigation lives in app.py."""

from typing import Any

import httpx
import pandas as pd
import streamlit as st
from pymongo import MongoClient

from dashboard.data import Sources, Unavailable
from dashboard.settings import DashboardSettings

STATUS_ICON = {
    "RELEVANT": "🟢",
    "NOT_RELEVANT": "⚪",
    "AMBIGUOUS": "🟡",
    "TECHNICAL_NOISE": "🔇",
    "PENDING_REVIEW": "🟠",
    "ERROR": "🔴",
}


@st.cache_resource
def sources() -> Sources:
    settings = DashboardSettings()  # values come from env
    mongo: MongoClient[dict[str, Any]] = MongoClient(
        settings.mongodb_uri.get_secret_value(), serverSelectionTimeoutMS=3000
    )
    return Sources(settings, mongo, httpx.Client())


def refresh_seconds() -> int:
    return int(sources()._settings.refresh_seconds)


def show_unavailable(value: object) -> bool:
    if isinstance(value, Unavailable):
        st.warning(f"{value.source} no disponible: {value.error}")
        return True
    return False


def table(rows: list[dict[str, Any]], *, key: str, link_change: bool = True) -> None:
    """Dataframe; selecting a row with a change_id opens its trace."""
    if not rows:
        st.info("Sin datos todavía.")
        return
    frame = pd.DataFrame(rows)
    if "status" in frame and frame["status"].isin(STATUS_ICON.keys()).any():
        frame.insert(0, "", frame["status"].map(STATUS_ICON).fillna(""))
    event = st.dataframe(
        frame,
        width="stretch",
        hide_index=True,
        key=key,
        on_select="rerun" if link_change and "change_id" in frame else "ignore",
        selection_mode="single-row",
    )
    selected = getattr(getattr(event, "selection", None), "rows", None)
    if selected and "change_id" in frame:
        change_id = frame.iloc[selected[0]]["change_id"]
        st.query_params["change_id"] = str(change_id)
        st.switch_page(TRACE_PAGE)


# ----------------------------------------------------------------------------------------
def overview() -> None:
    st.title("📡 Resumen")

    @st.fragment(run_every=refresh_seconds())
    def live() -> None:
        src = sources()
        try:
            counts = src.counts()
        except Exception as exc:  # MongoDB down must not break the page
            st.error(f"MongoDB no disponible: {exc}")
            counts = {}
        queues = src.queues()
        dlq = (
            sum(q["ready"] for q in queues if q["dead_letter"])
            if isinstance(queues, list)
            else None
        )
        cols = st.columns(7)
        cols[0].metric("Cambios", counts.get("changes", "-"))
        cols[1].metric("Evaluaciones", counts.get("assessments", "-"))
        cols[2].metric("🟠 Revisión humana", counts.get("pending_review", "-"))
        cols[3].metric("🔴 Errores", counts.get("errors", "-"))
        cols[4].metric("Outbox pendiente", counts.get("outbox_pending", "-"))
        cols[5].metric("Mensajes en DLQ", "-" if dlq is None else dlq)
        cols[6].metric("Cuentas PageCrawl", counts.get("accounts", "-"))

        left, right = st.columns([3, 2])
        with left:
            st.subheader("Servicios")
            health = src.services_health()
            st.dataframe(
                pd.DataFrame(
                    [
                        {"": "✅" if h["ok"] else "❌", **{k: v for k, v in h.items() if k != "ok"}}
                        for h in health
                    ]
                ),
                hide_index=True,
                width="stretch",
            )
            st.subheader("Colas RabbitMQ")
            if not show_unavailable(queues):
                st.dataframe(pd.DataFrame(queues), hide_index=True, width="stretch")
        with right:
            st.subheader("Evaluaciones por estado")
            try:
                status_counts = src.assessment_status_counts()
            except Exception:
                status_counts = {}
            if status_counts:
                st.bar_chart(pd.Series(status_counts, name="evaluaciones"))
            st.subheader("Alertas")
            alerts = src.alerts()
            if not show_unavailable(alerts) and isinstance(alerts, list):
                firing = [a for a in alerts if a["state"] != "inactive"]
                if firing:
                    for alert in firing:
                        icon = "🔥" if alert["state"] == "firing" else "⏳"
                        st.error(
                            f"{icon} **{alert['alert']}** ({alert['severity']}): {alert['summary']}"
                        )
                else:
                    st.success(f"Ninguna alerta activa ({len(alerts)} reglas evaluándose)")
        st.caption(f"Actualización automática cada {refresh_seconds()} s")

    live()


def ingestion() -> None:
    st.title("📥 Ingesta (PageCrawl)")
    src = sources()
    st.subheader("Cuentas")
    st.dataframe(pd.DataFrame(src.accounts()), hide_index=True, width="stretch")
    stored = src.prom_query("sum by (account) (ri_ingestion_changes_stored_total)")
    requests = src.prom_query("sum by (operation, status) (ri_ingestion_pagecrawl_requests_total)")
    failures = src.prom_query("sum by (scope) (ri_ingestion_poll_failures_total)")
    cols = st.columns(3)
    with cols[0]:
        st.caption("Cambios guardados (desde el arranque)")
        if not show_unavailable(stored):
            st.dataframe(pd.DataFrame(stored), hide_index=True)
    with cols[1]:
        st.caption("Peticiones a PageCrawl")
        if not show_unavailable(requests):
            st.dataframe(pd.DataFrame(requests), hide_index=True)
    with cols[2]:
        st.caption("Fallos de polling")
        if not show_unavailable(failures):
            st.dataframe(pd.DataFrame(failures), hide_index=True) if failures else st.success(
                "Sin fallos"
            )
    st.subheader("Últimos cambios detectados")
    accounts = [a["account"] for a in src.accounts()]
    account = st.selectbox("Cuenta", ["(todas)", *accounts])
    table(src.changes(account=None if account == "(todas)" else account), key="changes")


def executions() -> None:
    st.title("🧭 Evaluaciones y ejecuciones")
    src = sources()
    cols = st.columns(2)
    status = cols[0].selectbox("Estado final", ["(todos)", *STATUS_ICON])
    account = cols[1].text_input("Cuenta")
    st.subheader("Evaluaciones (selecciona una fila para ver su traza)")
    table(
        src.assessments(status=None if status == "(todos)" else status, account=account or None),
        key="assessments",
    )
    st.subheader("Historial de ejecuciones")
    table(src.executions(), key="executions")


def trace() -> None:
    st.title("🔎 Traza de un cambio")
    src = sources()
    change_id = st.text_input("change_id", value=st.query_params.get("change_id", ""))
    if not change_id:
        st.info("Introduce un change_id o selecciona una fila en otra página.")
        return
    st.query_params["change_id"] = change_id
    data = src.trace(change_id.strip())
    if data is None:
        st.error("Cambio desconocido")
        return
    if show_unavailable(data) or not isinstance(data, dict):
        return
    assessment = data.get("assessment") or {}
    final = assessment.get("final_result") or {}
    status = final.get("status", "—")
    st.header(f"{STATUS_ICON.get(status, '')} {status}  ·  {final.get('reason', '')}")
    st.caption(
        f"execution_id `{data['execution_id']}` · correlation_ids {data['correlation_ids']} · "
        f"modelo `{assessment.get('classifier')}` · prompt `{assessment.get('prompt_version')}`"
    )

    change = data.get("change") or {}
    render_change(src, change_id, change)
    flow_tab, chat_tab = st.tabs(["🧭 Flujo por nodo", "💬 Conversaciones con el modelo"])
    with flow_tab:
        render_flow(data)
    with chat_tab:
        render_chat(data.get("llm_interactions") or [])

    with st.expander("1 · Eventos publicados", expanded=False):
        st.dataframe(pd.DataFrame(data.get("events") or []), hide_index=True, width="stretch")

    execution = data.get("execution") or {}
    with st.expander(
        f"2 · Ejecución · {execution.get('attempt_count', 0)} intento(s)", expanded=True
    ):
        st.dataframe(
            pd.DataFrame(execution.get("attempts") or []), hide_index=True, width="stretch"
        )
        if assessment.get("errors"):
            st.write("**Errores por nodo:**")
            st.dataframe(pd.DataFrame(assessment["errors"]), hide_index=True, width="stretch")

    classification = final.get("classification") or {}
    with st.expander(f"3 · Clasificación · {classification.get('status')}", expanded=True):
        st.write(classification.get("explanation", ""))
        cols = st.columns(3)
        cols[0].metric("Confianza", classification.get("confidence", "—"))
        cols[1].metric("Siguiente acción", classification.get("recommended_next_action", "—"))
        cols[2].metric("Clasificador", classification.get("classifier", "—"))
        if classification.get("evidence"):
            st.write("**Evidencias (verificadas contra el texto):**")
            st.dataframe(pd.DataFrame(classification["evidence"]), hide_index=True, width="stretch")
        if classification.get("related_technologies") or classification.get("related_parameters"):
            st.write(
                f"**Tecnologías:** {classification.get('related_technologies')}  ·  "
                f"**Parámetros:** {classification.get('related_parameters')}"
            )
        if classification.get("error"):
            st.error(classification["error"])

    for investigation in data.get("investigations") or []:
        response = investigation.get("response") or {}
        tooling = response.get("tooling") or {}
        with st.expander(
            f"4 · Investigación del navegador · {response.get('status')} · selección {response.get('selection')}",
            expanded=True,
        ):
            st.caption(
                f"{tooling.get('mcp_server')} · {tooling.get('mcp_calls')} llamadas MCP · {response.get('error') or ''}"
            )
            shots = response.get("screenshots") or []
            if shots:
                images = [(src.artifact(s["storage_ref"]), s) for s in shots]
                gallery = st.columns(min(len(images), 3))
                for i, (image, shot) in enumerate(images):
                    if image:
                        gallery[i % len(gallery)].image(
                            image, caption=f"{shot['page_url']} (paso {shot['step']})"
                        )
            if response.get("extracted"):
                st.write("**Contenido extraído:**")
                st.dataframe(pd.DataFrame(response["extracted"]), hide_index=True, width="stretch")
            for extracted in response.get("extracted") or []:
                text = src.artifact(extracted["content_ref"])
                if text:
                    with st.popover(f"Texto: {extracted['scenario']} · {extracted['label'][:40]}"):
                        st.text(text.decode(errors="replace")[:5_000])
            st.write(
                "**El cambio es un documento (revisado con el MCP de PDF):**",
                response.get("detail_document_refs") or "—",
            )
            st.write(
                "**Documentos adjuntos o enlazados (recopilados para identificar parámetros):**",
                response.get("document_refs") or "—",
            )
            st.write("**Navegación:**")
            st.dataframe(
                pd.DataFrame(response.get("navigation") or []),
                hide_index=True,
                width="stretch",
            )
            st.write("**Llamadas MCP:**")
            st.dataframe(
                pd.DataFrame(investigation.get("mcp_calls") or []),
                hide_index=True,
                width="stretch",
            )

    documents = data.get("documents") or []
    with st.expander(f"5 · Documentos · {len(documents)}", expanded=bool(documents)):
        for document in documents:
            screening = document.get("screening") or {}
            verdict = {True: "🟢 relevante", False: "⚪ no relevante", None: "🟠 sin decidir"}[
                screening.get("relevant")
            ]
            st.write(
                f"**{document.get('document_url')}** · {verdict} · método `{screening.get('method')}` · "
                f"páginas {screening.get('pages_screened')}"
            )
            if screening.get("explanation"):
                st.caption(screening["explanation"])
            if screening.get("findings"):
                st.dataframe(pd.DataFrame(screening["findings"]), hide_index=True, width="stretch")
            if not screening:
                st.caption(
                    "Sin revisión registrada (LLM desactivado, documento no válido o fallo)."
                )


# Which graph node triggered each LLM purpose (ADR 0015).
PURPOSE_NODE = {
    "classify_relevance": "classify_relevance",
    "reassess_with_evidence": "reassess_with_evidence",
    "select_candidates": "investigate_change",
    "screen_document": "screen_documents",
    "screen_document_agent": "screen_documents",
    "screen_document_agent_verdict": "screen_documents",
}
PURPOSE_LABEL = {
    "classify_relevance": "Clasificación inicial (solo el cambio)",
    "reassess_with_evidence": "Decisión final con la evidencia investigada",
    "select_candidates": "Navegador: elegir elemento a abrir",
    "screen_document": "Revisión de PDF (vía rápida)",
    "screen_document_agent": "Agente PDF: paso con herramientas MCP",
    "screen_document_agent_verdict": "Agente PDF: veredicto final",
}


def purpose_label(call: dict[str, Any]) -> str:
    purpose = str(call.get("purpose", ""))
    return PURPOSE_LABEL.get(purpose, purpose)


def render_change(src: Sources, change_id: str, change: dict[str, Any]) -> None:
    """Everything PageCrawl knows about the change (ADR 0016)."""
    details = change.get("pagecrawl_details") or {}
    st.subheader("Cambio detectado en PageCrawl")
    st.write(
        f"**{change.get('page_name') or ''}** · {change.get('source_url')} · cuenta `{change.get('account_id')}` · "
        f"detectado {change.get('detected_at')}"
        + (f" · [abrir en PageCrawl]({details['app_url']})" if details.get("app_url") else "")
    )
    cols = st.columns(4)
    cols[0].metric("Estado PageCrawl", change.get("pagecrawl_status") or "-")
    cols[1].metric(
        "Prioridad IA",
        details.get("priority_score") or change.get("pagecrawl_priority_score") or "-",
    )
    cols[2].metric(
        "Diferencia visual",
        f"{details['visual_diff']} %" if details.get("visual_diff") is not None else "-",
    )
    cols[3].metric(
        "Elementos cambiados", sum(1 for e in details.get("elements") or [] if e.get("changed"))
    )
    if change.get("summary"):
        st.info(f"**Resumen IA de PageCrawl:** {change['summary']}")
    if not details:
        st.caption(
            "Sin detalles de PageCrawl (cambio anterior a ADR 0016: `python -m ingestion.enrich`)."
        )

    images = details.get("images") or {}
    tabs = st.tabs(
        ["Antes / después", "Elementos: antes y después", "Diff", "Tarjeta del diff", "Diff visual"]
    )
    with tabs[0]:
        image = src.artifact(images["before_after"]) if images.get("before_after") else None
        if image:
            st.image(
                image,
                caption="PageCrawl: página antes (izquierda) y después (derecha), con el cambio recuadrado",
            )
        else:
            st.caption("PageCrawl no tiene capturas para comparar este cambio.")
    with tabs[1]:
        for element in details.get("elements") or []:
            marker = "🔺 cambiado" if element.get("changed") else "sin cambios"
            difference = (
                f" · {element['difference']} %" if element.get("difference") is not None else ""
            )
            st.markdown(
                f"**{element.get('label') or element.get('element_id')}** · {marker}{difference}"
            )
            before, after = st.columns(2)
            before.caption("Antes")
            before.code(
                element.get("before") or "(sin lectura anterior)", language=None, wrap_lines=True
            )
            after.caption("Después")
            after.code(element.get("after") or "", language=None, wrap_lines=True)
    with tabs[2]:
        if details.get("diff_markdown"):
            st.markdown(details["diff_markdown"])
        diff = src.change_diff(change_id)
        if diff:
            with st.popover("Diff en bruto (patch)"):
                st.code(diff[:20_000], language="diff")
    with tabs[3]:
        image = src.artifact(images["diff_card"]) if images.get("diff_card") else None
        st.image(image) if image else st.caption("Sin tarjeta de diff.")
    with tabs[4]:
        image = src.artifact(images["visual_diff"]) if images.get("visual_diff") else None
        st.image(image) if image else st.caption("Sin diff visual.")
    if details.get("errors"):
        st.warning("Detalles no disponibles: " + "; ".join(details["errors"]))


def render_llm_call(call: dict[str, Any]) -> None:
    tokens = call.get("usage") or {}
    st.caption(
        f"{call.get('service')} · `{call.get('model')}` · prompt `{call.get('prompt_version')}` · "
        f"{call.get('duration_ms')} ms · tokens {tokens.get('input_tokens', '?')}→{tokens.get('output_tokens', '?')}"
        + (f" · ❌ {call.get('error')}" if call.get("outcome") == "error" else "")
    )
    tabs = st.tabs(["Respuesta del modelo", "Prompt enviado"])
    with tabs[0]:
        response = call.get("response") or {}
        if response.get("tool_calls"):
            for tool_call in response["tool_calls"]:
                st.write(f"→ **{tool_call['name']}**")
                st.json(tool_call["args"], expanded=True)
        if response.get("content"):
            st.markdown(response["content"])
        if not response and call.get("error"):
            st.error(call["error"])
    with tabs[1]:
        for message in call.get("messages") or []:
            role = {
                "system": "⚙️ system",
                "human": "👤 usuario",
                "ai": "🤖 modelo",
                "tool": "🛠️ herramienta",
            }.get(message.get("role"), message.get("role"))
            st.write(f"**{role}**")
            if message.get("tool_calls"):
                st.json(message["tool_calls"], expanded=False)
            if message.get("content"):
                st.code(message["content"], language=None, wrap_lines=True)


ROLE_STYLE = {
    "system": ("⚙️", "Sistema"),
    "human": ("👤", "Entrada"),
    "ai": ("🤖", "Modelo"),
    "tool": ("🛠️", "Herramienta"),
}


def conversations(calls: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group consecutive calls that continue the same dialogue (agent turns): a call whose
    messages start with the previous call's messages plus its answer is the next turn."""
    groups: list[list[dict[str, Any]]] = []
    for call in calls:
        previous = groups[-1][-1] if groups else None
        if previous and _continues(previous, call):
            groups[-1].append(call)
        else:
            groups.append([call])
    return groups


def _continues(previous: dict[str, Any], call: dict[str, Any]) -> bool:
    before = previous.get("messages") or []
    after = call.get("messages") or []
    return (
        previous.get("service") == call.get("service")
        and len(after) > len(before)
        and [m.get("content") for m in after[: len(before)]] == [m.get("content") for m in before]
    )


def chat_bubble(message: dict[str, Any]) -> None:
    avatar, title = ROLE_STYLE.get(str(message.get("role")), ("💬", str(message.get("role"))))
    with st.chat_message("user" if message.get("role") == "human" else "assistant", avatar=avatar):
        st.caption(title)
        if message.get("role") == "system":
            with st.expander("Instrucciones del sistema", expanded=False):
                st.code(message.get("content", ""), language=None, wrap_lines=True)
            return
        if message.get("tool_calls"):
            for tool_call in message["tool_calls"]:
                st.markdown(f"Llama a **`{tool_call['name']}`**")
                st.json(tool_call.get("args") or {}, expanded=True)
        content = message.get("content")
        if content:
            if message.get("role") == "ai" and content.lstrip().startswith(("{", "[")):
                st.code(content, language="json", wrap_lines=True)
            else:
                st.code(content, language=None, wrap_lines=True)
        if message.get("truncated_chars"):
            st.caption(
                f"(mostrados {len(content or '')} de {message['truncated_chars']} caracteres)"
            )


def render_chat(calls: list[dict[str, Any]]) -> None:
    if not calls:
        st.caption("Sin conversaciones registradas para este cambio (ADR 0015).")
        return
    for index, group in enumerate(conversations(calls), start=1):
        first = group[0]
        tokens_in = sum((c.get("usage") or {}).get("input_tokens") or 0 for c in group)
        tokens_out = sum((c.get("usage") or {}).get("output_tokens") or 0 for c in group)
        duration = sum(c.get("duration_ms") or 0 for c in group)
        st.markdown(
            f"#### {index}. {purpose_label(first)}"
            + (f" · {len(group)} turnos" if len(group) > 1 else "")
        )
        st.caption(
            f"{first.get('service')} · `{first.get('model')}` · prompt `{first.get('prompt_version')}` · "
            f"{duration} ms · tokens {tokens_in}→{tokens_out}"
        )
        shown = 0
        for call in group:
            messages = call.get("messages") or []
            # Skip what the previous turn already showed (its messages + its answer).
            for message in messages[shown:]:
                chat_bubble(message)
            response = call.get("response") or {}
            if response:
                chat_bubble({"role": "ai", **response})
            elif call.get("error"):
                with st.chat_message("assistant", avatar="❌"):
                    st.error(call["error"])
            shown = len(messages) + 1
        st.divider()


def render_flow(data: dict[str, Any]) -> None:
    nodes = data.get("nodes") or []
    calls = data.get("llm_interactions") or []
    st.subheader("Flujo por nodo y razonamiento del modelo")
    if not nodes:
        st.caption("Sin línea de tiempo de nodos (ejecuciones anteriores a ADR 0015).")
    by_node: dict[str, list[dict[str, Any]]] = {}
    for call in calls:
        by_node.setdefault(PURPOSE_NODE.get(call.get("purpose", ""), "other"), []).append(call)
    shown: set[str] = set()
    for index, event in enumerate(nodes, start=1):
        node = event.get("node", "?")
        icon = "✅" if event.get("outcome") == "ok" else "❌"
        node_calls = by_node.get(node, []) if node not in shown else []
        shown.add(node)
        label = f"{icon} {index}. {node} · {event.get('duration_ms')} ms" + (
            f" · 🧠 {len(node_calls)} llamada(s) al LLM" if node_calls else ""
        )
        with st.expander(label, expanded=bool(node_calls)):
            if event.get("error"):
                st.error(event["error"])
            if event.get("summary"):
                st.json(event["summary"], expanded=True)
            for number, call in enumerate(node_calls, start=1):
                st.markdown(f"**🧠 {number}. {purpose_label(call)}**")
                render_llm_call(call)
                st.divider()
    leftovers = [c for node, group in by_node.items() if node not in shown for c in group]
    if leftovers:
        with st.expander(f"🧠 Otras llamadas al LLM · {len(leftovers)}"):
            for call in leftovers:
                st.markdown(f"**{purpose_label(call)}**")
                render_llm_call(call)


def llm() -> None:
    st.title("🧠 Interacciones con el LLM")
    src = sources()
    purpose = st.selectbox("Propósito", ["(todos)", *PURPOSE_LABEL])
    table(src.llm_interactions(purpose=None if purpose == "(todos)" else purpose), key="llm")


def browser() -> None:
    st.title("🌐 Investigaciones del navegador")
    src = sources()
    calls = src.prom_query("sum by (tool, ok) (ri_browser_mcp_calls_total)")
    if not show_unavailable(calls) and calls:
        frame = pd.DataFrame(calls).pivot_table(
            index="tool", columns="ok", values="value", fill_value=0
        )
        st.caption("Llamadas a Playwright MCP por herramienta (desde el arranque)")
        st.bar_chart(frame)
    table(src.investigations(), key="investigations")


def documents() -> None:
    st.title("📄 Documentos revisados")
    src = sources()
    stats = src.prom_query("sum by (status, relevant, reused) (ri_documents_screenings_total)")
    if not show_unavailable(stats) and stats:
        st.dataframe(pd.DataFrame(stats), hide_index=True)
    table(src.screenings(), key="screenings")


METRICS = {
    "Ejecuciones por resultado (/min)": "sum by (outcome) (rate(ri_orchestrator_workflow_runs_total[5m])) * 60",
    "Evaluaciones por estado (/min)": "sum by (status) (rate(ri_orchestrator_assessments_total[5m])) * 60",
    "Duración de ejecuciones p95 (s)": "histogram_quantile(0.95, sum by (le) (rate(ri_orchestrator_workflow_duration_seconds_bucket[5m])))",
    "Llamadas LLM por servicio y resultado (/min)": "sum by (job, outcome) (rate(ri_llm_calls_total[5m])) * 60",
    "Latencia LLM p95 (s)": "histogram_quantile(0.95, sum by (le, job) (rate(ri_llm_call_duration_seconds_bucket[5m])))",
    "Tokens LLM (/min)": "sum by (job, kind) (rate(ri_llm_tokens_total[5m])) * 60",
    "Coste LLM acumulado": "sum by (model) (ri_llm_cost_total)",
    "Llamadas MCP por herramienta (/min)": "sum by (tool) (rate(ri_browser_mcp_calls_total[5m])) * 60",
    "Revisiones de documentos (/min)": "sum by (status) (rate(ri_documents_screenings_total[5m])) * 60",
    "Peticiones a PageCrawl (/min)": "sum by (operation, status) (rate(ri_ingestion_pagecrawl_requests_total[5m])) * 60",
    "Mensajes en colas": "sum by (queue) (rabbitmq_detailed_queue_messages)",
    "HTTP 5xx por servicio (/min)": 'sum by (job) (rate(ri_http_requests_total{status=~"5.."}[5m])) * 60',
}


def metrics() -> None:
    st.title("📈 Métricas")
    src = sources()
    minutes = st.select_slider(
        "Ventana",
        options=[15, 60, 180, 720, 1440],
        value=60,
        format_func=lambda m: f"{m // 60} h" if m >= 60 else f"{m} min",
    )
    cols = st.columns(2)
    for i, (title, query) in enumerate(METRICS.items()):
        with cols[i % 2]:
            st.subheader(title)
            rows = src.prom_range(query, minutes)
            if show_unavailable(rows):
                continue
            if not rows:
                st.caption("Sin datos en esta ventana")
                continue
            frame = pd.DataFrame(rows).pivot_table(index="time", columns="series", values="value")
            st.line_chart(frame)
            st.caption(f"`{query}`")


def operations() -> None:
    st.title("🚨 Alertas y colas")
    src = sources()

    @st.fragment(run_every=refresh_seconds())
    def live() -> None:
        alerts = src.alerts()
        st.subheader("Reglas de alerta")
        if not show_unavailable(alerts):
            st.dataframe(pd.DataFrame(alerts), hide_index=True, width="stretch")
        st.subheader("Colas")
        queues = src.queues()
        if not show_unavailable(queues) and isinstance(queues, list):
            st.dataframe(pd.DataFrame(queues), hide_index=True, width="stretch")
            if any(q["dead_letter"] and q["ready"] for q in queues):
                st.error(
                    "Hay mensajes en una DLQ: revisa su contenido en RabbitMQ (http://localhost:15672) y la traza del cambio."
                )
        st.subheader("Enlaces")
        st.markdown(
            "- Prometheus: http://localhost:9090 · RabbitMQ: http://localhost:15672\n"
            "- Logs: `docker compose logs -f orchestrator browser documents ingestion`\n"
            "- Guía de pruebas: `docs/testing.md`"
        )

    live()


TRACE_PAGE = st.Page(trace, title="Traza", icon="🔎", url_path="trace")
