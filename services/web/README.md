# web

Public-facing, read-only web app for compliance analysts: the register of detected changes with their assessment, and per change the verdict with its evidence, the workflow band (how the LangGraph run went), PageCrawl details, the browser investigation, documents and the model conversations.

- Static HTML/CSS/JS in `public/` (no framework, no build step), served by nginx (`nginx.conf`).
- nginx proxies `GET /api/*` to the orchestrator's read-only API: `/v1/changes`, `/v1/traces/{change_id}`, `/v1/changes/{change_id}/diff`, `/v1/artifacts?ref=`. Other methods are refused.
- Untrusted page/PDF/model text is rendered as text only; CSP allows scripts, styles and fonts from this origin only.
- No authentication: bound to `127.0.0.1:8080`. Add authentication before exposing it.

```bash
docker compose up -d --build web      # http://localhost:8080
```

The Streamlit console (`services/dashboard`, port 8501) remains the technical view (metrics, queues, LLM audit).
