"""
FastAPI application entry point.

Wires together the health endpoint, interactive prototype UI, and /api/v1/diagnose SSE route.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from api.config import settings
from api.routes.diagnose import router as diagnose_router

app = FastAPI(
    title="AI Incident Copilot",
    description=(
        "Production-grade AI agent for autonomous incident diagnosis "
        "using Hybrid RAG and structured agentic reasoning."
    ),
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS — restrict in production
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.is_development else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(diagnose_router, prefix="/api/v1")

PROTOTYPE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AI Incident Copilot — Prototype</title>
  <style>
    :root {
      --bg: #0b1020; --panel: #131a2e; --border: #253052;
      --text: #e6ecf8; --muted: #9aa7c7; --accent: #5b8cff;
      --ok: #34d399; --warn: #fbbf24; --err: #f87171;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 32px 20px; background: var(--bg); color: var(--text);
      font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    }
    .wrap { max-width: 920px; margin: 0 auto; }
    h1 { margin: 0 0 6px; font-size: 1.65rem; }
    .sub { color: var(--muted); margin: 0 0 20px; font-size: 0.95rem; }
    .card {
      background: var(--panel); border: 1px solid var(--border);
      border-radius: 12px; padding: 18px; margin-bottom: 16px;
    }
    textarea {
      width: 100%; min-height: 74px; padding: 12px; border-radius: 8px;
      border: 1px solid var(--border); background: #0c1224; color: var(--text);
      font-size: 0.96rem; resize: vertical;
    }
    .row { display: flex; gap: 10px; align-items: center; margin-top: 12px; flex-wrap: wrap; }
    button {
      background: var(--accent); color: #fff; border: none; border-radius: 8px;
      padding: 10px 18px; font-weight: 600; cursor: pointer;
    }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
    .chip {
      background: #1b2542; color: var(--muted); border: 1px solid var(--border);
      padding: 6px 10px; font-size: 0.8rem; border-radius: 999px; font-weight: 500;
    }
    .chip:hover { color: var(--text); border-color: var(--accent); }
    .log-item {
      padding: 8px 10px; border-left: 3px solid var(--accent);
      background: #0e1529; margin-bottom: 8px; border-radius: 4px; font-size: 0.88rem;
    }
    .log-item.ok { border-left-color: var(--ok); }
    .log-item.err { border-left-color: var(--err); }
    .log-item.warn { border-left-color: var(--warn); }
    pre {
      white-space: pre-wrap; word-break: break-word; margin: 0;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.88rem;
      line-height: 1.5;
    }
    a { color: var(--accent); }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>AI Incident Copilot</h1>
    <p class="sub">
      Autonomous SRE Diagnosis (Rewriter &rarr; Planner &rarr; Hybrid RAG + SQLite Tools &rarr; Critic)
      &middot; <a href="/docs">Swagger API</a> &middot; <a href="/health">Health</a>
    </p>
    <div class="card">
      <textarea id="query" placeholder="Describe the incident (include timestamp if known)...">Checkout is returning 503 errors with slow latency around 2026-10-14 14:00</textarea>
      <div class="row">
        <button id="runBtn" onclick="runDiagnosis()">Diagnose Incident</button>
        <button class="chip" onclick="setSample('Checkout is returning 503 errors with slow latency around 2026-10-14 14:00')">RB-001: Checkout 503</button>
        <button class="chip" onclick="setSample('Payment gateway is failing with 429 and 504 errors around 2026-10-12 18:01')">RB-002: Stripe 429</button>
        <button class="chip" onclick="setSample('Order service /orders endpoint is very slow around 2026-10-13 15:32')">RB-005: N+1 Queries</button>
        <button class="chip" onclick="setSample('Auth service is crashing with 502 errors around 2026-10-13 09:02')">RB-006: Memory Leak</button>
        <button class="chip" onclick="setSample('Auth service /token suddenly failing 100% around 2026-10-14 03:01')">RB-008: TLS Expired</button>
        <button class="chip" onclick="setSample('Inventory service returning fast 503 errors around 2026-10-14 10:16')">RB-015: Circuit Open</button>
      </div>
    </div>
    <div class="card">
      <strong>Live Reasoning Trace</strong>
      <div id="trace" style="margin-top:10px;"><span style="color:var(--muted)">Waiting for query...</span></div>
    </div>
    <div class="card">
      <strong id="finalTitle">Final Grounded Diagnosis</strong>
      <pre id="final" style="margin-top:10px;color:var(--muted)">No diagnosis yet.</pre>
    </div>
  </div>
  <script>
    function esc(s) {
      return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    }
    function setSample(text) { document.getElementById('query').value = text; }
    function addTrace(html, cls = '') {
      const box = document.getElementById('trace');
      const div = document.createElement('div');
      div.className = 'log-item ' + cls;
      div.innerHTML = html;
      box.appendChild(div);
    }
    function handleSseFrame(frame, finalEl, finalTitle, state) {
      const dataLines = frame.split(/\r?\n/).filter(l => l.startsWith('data:'));
      if (!dataLines.length) return;
      const payload = JSON.parse(dataLines.map(l => l.slice(5).trim()).join('\n'));
      if (payload.type === 'status') {
        addTrace('<b>[' + esc(payload.stage) + ']</b> ' + esc(payload.message));
      } else if (payload.type === 'rewrite') {
        addTrace('<b>Rewritten:</b> ' + esc(payload.rewritten_query), 'ok');
      } else if (payload.type === 'plan') {
        addTrace('<b>Plan:</b><br>' + payload.steps.map(esc).join('<br>'), 'ok');
      } else if (payload.type === 'tool_call') {
        addTrace('<b>Calling</b> <code>' + esc(payload.tool) + '</code> ' + esc(payload.arguments));
      } else if (payload.type === 'tool_result') {
        addTrace('<b>Result</b> <code>' + esc(payload.tool) + '</code> success=' + esc(payload.success) + ' (' + esc(payload.latency_ms) + 'ms)', payload.success ? 'ok' : 'err');
      } else if (payload.type === 'draft') {
        state.lastDraft = payload.diagnosis || '';
        if (state.lastDraft) {
          finalTitle.textContent = 'Draft Diagnosis (verifying with Critic...)';
          finalEl.style.color = 'var(--text)';
          finalEl.textContent = state.lastDraft;
        }
      } else if (payload.type === 'critique') {
        addTrace('<b>Critic:</b> grounded=' + esc(payload.is_grounded) + ' — ' + esc(payload.feedback), payload.is_grounded ? 'ok' : 'warn');
      } else if (payload.type === 'final') {
        state.gotFinal = true;
        finalTitle.textContent = 'Final Grounded Diagnosis';
        finalEl.style.color = 'var(--text)';
        finalEl.textContent = payload.diagnosis || state.lastDraft || 'Completed with no text output.';
      } else if (payload.type === 'error') {
        state.gotFinal = true;
        addTrace('<b>Error:</b> ' + esc(payload.message), 'err');
        finalTitle.textContent = 'Diagnosis Error';
        finalEl.style.color = 'var(--err)';
        finalEl.textContent = payload.message;
      }
    }
    async function runDiagnosis() {
      const btn = document.getElementById('runBtn');
      const query = document.getElementById('query').value.trim();
      const trace = document.getElementById('trace');
      const finalEl = document.getElementById('final');
      const finalTitle = document.getElementById('finalTitle');
      if (!query) return;

      btn.disabled = true;
      trace.innerHTML = '';
      finalTitle.textContent = 'Final Grounded Diagnosis';
      finalEl.style.color = 'var(--muted)';
      const started = Date.now();
      const state = { lastDraft: '', gotFinal: false };
      const timer = setInterval(() => {
        if (!state.gotFinal && !state.lastDraft) {
          const secs = Math.floor((Date.now() - started) / 1000);
          finalEl.textContent = 'Investigating... (' + secs + 's)';
        }
      }, 500);
      finalEl.textContent = 'Investigating... (0s)';

      try {
        const res = await fetch('/api/v1/diagnose', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ query, stream: true }),
        });
        if (!res.ok) {
          throw new Error('HTTP ' + res.status + ': ' + (await res.text()));
        }
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        while (true) {
          const { value, done } = await reader.read();
          if (value) buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split(/\r?\n\r?\n/);
          buffer = done ? '' : (frames.pop() || '');
          for (const frame of frames) {
            if (frame.trim()) handleSseFrame(frame, finalEl, finalTitle, state);
          }
          if (done) {
            if (buffer.trim()) handleSseFrame(buffer, finalEl, finalTitle, state);
            break;
          }
        }
        if (!state.gotFinal) {
          finalTitle.textContent = state.lastDraft ? 'Final Grounded Diagnosis (from Draft)' : 'Final Grounded Diagnosis';
          if (!state.lastDraft) {
            finalEl.style.color = 'var(--warn)';
            finalEl.textContent = 'Stream ended before final diagnosis arrived. Check trace above.';
          }
        }
      } catch (e) {
        addTrace('<b>Error:</b> ' + esc(e.message), 'err');
        finalTitle.textContent = 'Diagnosis Error';
        finalEl.style.color = 'var(--err)';
        finalEl.textContent = e.message;
      } finally {
        clearInterval(timer);
        btn.disabled = false;
      }
    }
  </script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse, tags=["ui"])
async def prototype_ui() -> HTMLResponse:
    """Serve the interactive Incident Copilot prototype UI."""
    return HTMLResponse(content=PROTOTYPE_HTML)


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    """Liveness check endpoint."""
    return {"status": "ok", "env": settings.app_env}
