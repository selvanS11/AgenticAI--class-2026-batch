"""
app.py — ML Analyst v2: LangGraph Multi-Agent Streamlit App
"""

import streamlit as st
import pandas as pd
import sys, io, traceback, base64, json
from pathlib import Path

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="ML Analyst · Multi-Agent",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── CSS ───────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=Outfit:wght@300;400;500;600;700&display=swap');

:root {
    --bg:        #080b12;
    --surface:   #0f1320;
    --surface2:  #161d2e;
    --surface3:  #1c2540;
    --border:    #252d42;
    --accent:    #6c63ff;
    --accent2:   #00d2d3;
    --warn:      #ffd32a;
    --danger:    #ff4757;
    --success:   #2ed573;
    --text:      #dfe6f5;
    --muted:     #6b7594;

    /* agent colours */
    --orch:    #fd79a8;
    --eda:     #6c63ff;
    --clean:   #00d2d3;
    --feat:    #ffd32a;
    --model:   #ff4757;
    --eval:    #2ed573;
    --report:  #a29bfe;
}

html, body, [data-testid="stAppViewContainer"] {
    background: var(--bg) !important;
    color: var(--text) !important;
    font-family: 'Outfit', sans-serif !important;
}
[data-testid="stSidebar"] { background: var(--surface) !important; border-right: 1px solid var(--border) !important; }
[data-testid="stSidebar"] * { color: var(--text) !important; }
h1,h2,h3,h4 { font-family: 'IBM Plex Mono', monospace !important; }

/* Buttons */
.stButton > button {
    background: var(--accent) !important; color: white !important;
    border: none !important; border-radius: 8px !important;
    font-family: 'Outfit', sans-serif !important; font-weight: 600 !important;
    padding: 0.5rem 1.4rem !important; transition: all .2s !important;
}
.stButton > button:hover { background: #857df9 !important; transform: translateY(-1px) !important; box-shadow: 0 4px 20px rgba(108,99,255,.4) !important; }
.btn-approve > button { background: var(--success) !important; }
.btn-approve > button:hover { background: #26b85e !important; }
.btn-danger  > button { background: var(--danger)  !important; }
.btn-danger  > button:hover  { background: #e03e4a !important; }

/* Code */
div[data-testid="stCodeBlock"] { border:1px solid var(--border) !important; border-radius:10px !important; background:var(--surface2) !important; }

/* Agent cards */
.agent-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 1.1rem 1.4rem;
    margin-bottom: .7rem;
    transition: border-color .3s, box-shadow .3s;
}
.agent-card.active  { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent), 0 4px 28px rgba(108,99,255,.18); }
.agent-card.done    { border-color: var(--success); opacity:.8; }
.agent-card.waiting { border-color: var(--warn); }
.agent-card.error   { border-color: var(--danger); }

.badge { display:inline-block; padding:2px 10px; border-radius:20px; font-size:.7rem; font-weight:700; font-family:'IBM Plex Mono',monospace; text-transform:uppercase; letter-spacing:.06em; }
.b-active  { background:rgba(108,99,255,.2); color:var(--accent); }
.b-done    { background:rgba(46,213,115,.2); color:var(--success); }
.b-waiting { background:rgba(255,211,42,.2); color:var(--warn); }
.b-error   { background:rgba(255,71,87,.2);  color:var(--danger); }
.b-pending { background:rgba(107,117,148,.15);color:var(--muted); }

/* Orchestrator log */
.orch-log { background:var(--surface2); border:1px solid var(--border); border-radius:10px; padding:.9rem 1.1rem; font-family:'IBM Plex Mono',monospace; font-size:.75rem; color:var(--text); max-height:220px; overflow-y:auto; }
.orch-line { padding:2px 0; border-bottom:1px solid var(--border); }
.orch-line:last-child { border:none; }

/* Agent pipeline visual */
.pipeline-viz { display:flex; align-items:center; gap:.4rem; flex-wrap:wrap; margin:1rem 0; }
.pip-node { display:flex; align-items:center; gap:.4rem; background:var(--surface2); border:1.5px solid var(--border); border-radius:8px; padding:.35rem .8rem; font-size:.78rem; font-weight:600; transition:all .3s; }
.pip-node.active  { border-color:var(--accent); background:rgba(108,99,255,.15); color:var(--accent); }
.pip-node.done    { border-color:var(--success); background:rgba(46,213,115,.1);  color:var(--success); }
.pip-arrow { color:var(--muted); font-size:.9rem; }

/* Output block */
.out-block { background:var(--surface2); border:1px solid var(--border); border-radius:8px; padding:.9rem 1rem; font-family:'IBM Plex Mono',monospace; font-size:.76rem; color:var(--text); white-space:pre-wrap; max-height:300px; overflow-y:auto; margin-top:.5rem; }

/* Report */
.report-wrap { background:var(--surface); border:1px solid var(--border); border-radius:14px; padding:2rem 2.5rem; line-height:1.85; }
.report-wrap h2 { color:var(--accent2); margin-top:1.5rem; }
.report-wrap h3 { color:var(--warn); }
.report-wrap table { border-collapse:collapse; width:100%; margin:.5rem 0; }
.report-wrap th,td { border:1px solid var(--border); padding:.4rem .8rem; font-size:.85rem; }
.report-wrap th { background:var(--surface2); color:var(--accent); }

/* metrics row */
.metric-row { display:flex; gap:.8rem; flex-wrap:wrap; margin:.6rem 0; }
.metric-box  { background:var(--surface2); border:1px solid var(--border); border-radius:10px; padding:.7rem 1rem; flex:1; min-width:110px; }
.metric-box .val { font-size:1.35rem; font-weight:700; font-family:'IBM Plex Mono',monospace; color:var(--accent); }
.metric-box .lbl { font-size:.7rem; color:var(--muted); margin-top:2px; }

/* inputs */
[data-testid="stSelectbox"]>div,[data-testid="stMultiSelect"]>div { background:var(--surface2) !important; border-color:var(--border) !important; }
[data-testid="stTextArea"] textarea,[data-testid="stTextInput"] input { background:var(--surface2) !important; color:var(--text) !important; border-color:var(--border) !important; }
hr { border-color:var(--border) !important; }
::-webkit-scrollbar{width:5px;height:5px}::-webkit-scrollbar-track{background:var(--surface)}::-webkit-scrollbar-thumb{background:var(--border);border-radius:3px}
</style>
""", unsafe_allow_html=True)


# ── Session state ─────────────────────────────────────────────────────────────
DEFAULTS = {
    "df": None, "filename": None, "target_col": None, "method": None,
    "extra": "",
    "steps": [],           # final steps list with code/output
    "plan": [],
    "orch_log": [],
    "current_step": 0,     # which step is awaiting human approval
    "phase": "upload",     # upload | configure | generating | reviewing | done
    "report": None,
    "exec_globals": {},
    "api_key": "",
    "graph_generated": False,
}
for k, v in DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = v


# ── Helpers ───────────────────────────────────────────────────────────────────
AGENT_META = {
    "eda_agent":      {"label": "EDA",        "icon": "🔍", "color": "var(--eda)"},
    "cleaning_agent": {"label": "Cleaning",   "icon": "🧹", "color": "var(--clean)"},
    "feature_agent":  {"label": "Features",   "icon": "⚙️", "color": "var(--feat)"},
    "model_agent":    {"label": "Model",      "icon": "🤖", "color": "var(--model)"},
    "eval_agent":     {"label": "Eval",       "icon": "📊", "color": "var(--eval)"},
    "report_agent":   {"label": "Report",     "icon": "📋", "color": "var(--report)"},
}

def df_info_str(df: pd.DataFrame) -> str:
    lines = [
        f"Shape: {df.shape[0]} rows x {df.shape[1]} cols",
        f"Columns: {list(df.columns)}",
        f"Dtypes:\n{df.dtypes.to_string()}",
        f"Nulls:\n{df.isnull().sum().to_string()}",
        f"Head(3):\n{df.head(3).to_string()}",
    ]
    return "\n".join(lines)

def run_code(code: str) -> tuple[bool, str]:
    buf = io.StringIO()
    old_out, old_err = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = buf
    try:
        exec(compile(code, "<agent_step>", "exec"), st.session_state.exec_globals)
        sys.stdout, sys.stderr = old_out, old_err
        return True, buf.getvalue() or "(completed — no output)"
    except Exception:
        sys.stdout, sys.stderr = old_out, old_err
        return False, traceback.format_exc()

def badge(status: str) -> str:
    cls = {"active":"b-active","done":"b-done","waiting":"b-waiting","error":"b-error","pending":"b-pending"}.get(status,"b-pending")
    return f'<span class="badge {cls}">{status}</span>'

def pipeline_viz(steps, current):
    nodes = []
    for i, s in enumerate(steps):
        st_val = s.get("status","pending")
        cls = "done" if st_val=="done" else ("active" if i==current else "")
        meta = AGENT_META.get(s["agent"], {"label":s["agent"],"icon":"●"})
        nodes.append(f'<div class="pip-node {cls}">{meta["icon"]} {meta["label"]}</div>')
        if i < len(steps)-1:
            nodes.append('<span class="pip-arrow">→</span>')
    return '<div class="pipeline-viz">' + "".join(nodes) + '</div>'

def render_output(output: str):
    """Render output, detecting PLOT: base64 images."""
    lines = output.split("\n")
    text_lines = []
    for line in lines:
        if line.startswith("PLOT:"):
            if text_lines:
                st.markdown(f"<div class='out-block'>{chr(10).join(text_lines)}</div>", unsafe_allow_html=True)
                text_lines = []
            try:
                img_data = line[5:]
                st.image(base64.b64decode(img_data), width='stretch')
            except Exception:
                text_lines.append(line)
        else:
            text_lines.append(line)
    if text_lines:
        st.markdown(f"<div class='out-block'>{chr(10).join(text_lines)}</div>", unsafe_allow_html=True)


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🧠 ML Analyst")
    st.markdown("<p style='color:var(--muted);font-size:.78rem'>LangGraph · Multi-Agent Pipeline</p>", unsafe_allow_html=True)
    st.divider()

    api_key = st.text_input("OpenAI API Key", type="password",
                             value=st.session_state.api_key, placeholder="sk-...")
    if api_key:
        st.session_state.api_key = api_key

    st.divider()

    # Agent legend
    st.markdown("**Agent Network**")
    orch_html = '<div style="display:flex;align-items:center;gap:.5rem;padding:3px 0"><span style="color:var(--orch);font-size:1rem">🧠</span><span style="font-size:.8rem;font-weight:700;color:var(--orch)">Orchestrator</span><span style="font-size:.7rem;color:var(--muted)">· Master</span></div>'
    st.markdown(orch_html, unsafe_allow_html=True)

    for name, meta in AGENT_META.items():
        done_steps = [s for s in st.session_state.steps if s["agent"] == name]
        status_icon = "✅" if done_steps and done_steps[0].get("status")=="done" else ("⚡" if name == AGENT_META.get(st.session_state.steps[st.session_state.current_step]["agent"] if st.session_state.steps and st.session_state.current_step < len(st.session_state.steps) else "","") else "○")
        color = meta["color"]
        st.markdown(
            f'<div style="display:flex;align-items:center;gap:.5rem;padding:3px 0">'
            f'<span style="color:{color};font-size:.9rem">{meta["icon"]}</span>'
            f'<span style="font-size:.78rem;color:{color};font-weight:600">{meta["label"]} Agent</span>'
            f'</div>',
            unsafe_allow_html=True
        )

    if st.session_state.phase == "done":
        st.divider()
        if st.button("🔄 New Analysis"):
            for k, v in DEFAULTS.items():
                st.session_state[k] = v
            st.rerun()


# ── PHASE: UPLOAD ─────────────────────────────────────────────────────────────
if st.session_state.phase == "upload":
    st.markdown("# 🧠 ML Analyst")
    st.markdown("<p style='color:var(--muted);margin-top:-.4rem'>Multi-Agent LangGraph Pipeline · Human-in-the-Loop</p>", unsafe_allow_html=True)
    st.divider()

    # Architecture diagram
    st.markdown("### How it works")
    arch_html = """
    <div style="background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:1.2rem 1.5rem;margin-bottom:1.5rem">
        <div style="display:flex;align-items:center;gap:1rem;flex-wrap:wrap">
            <div style="background:rgba(253,121,168,.15);border:1.5px solid var(--orch);border-radius:10px;padding:.5rem 1rem;font-size:.82rem;font-weight:700;color:var(--orch)">🧠 Orchestrator Agent<br><span style="font-weight:400;font-size:.72rem;color:var(--muted)">Plans · Delegates · Monitors</span></div>
            <span style="color:var(--muted)">↓ delegates to</span>
            <div style="display:flex;gap:.4rem;flex-wrap:wrap">
                <div style="background:rgba(108,99,255,.12);border:1px solid var(--eda);border-radius:8px;padding:.3rem .7rem;font-size:.76rem;color:var(--eda)">🔍 EDA</div>
                <div style="background:rgba(0,210,211,.1); border:1px solid var(--clean);border-radius:8px;padding:.3rem .7rem;font-size:.76rem;color:var(--clean)">🧹 Cleaning</div>
                <div style="background:rgba(255,211,42,.1); border:1px solid var(--feat);border-radius:8px;padding:.3rem .7rem;font-size:.76rem;color:var(--feat)">⚙️ Features</div>
                <div style="background:rgba(255,71,87,.1);  border:1px solid var(--model);border-radius:8px;padding:.3rem .7rem;font-size:.76rem;color:var(--model)">🤖 Model</div>
                <div style="background:rgba(46,213,115,.1); border:1px solid var(--eval);border-radius:8px;padding:.3rem .7rem;font-size:.76rem;color:var(--eval)">📊 Eval</div>
                <div style="background:rgba(162,155,254,.1);border:1px solid var(--report);border-radius:8px;padding:.3rem .7rem;font-size:.76rem;color:var(--report)">📋 Report</div>
            </div>
        </div>
        <p style="color:var(--muted);font-size:.78rem;margin-top:.8rem;margin-bottom:0">Each agent generates executable Python code → you review & approve before it runs → results feed into the next agent</p>
    </div>"""
    st.markdown(arch_html, unsafe_allow_html=True)

    st.markdown("### Upload your dataset")
    uploaded = st.file_uploader("CSV or Excel", type=["csv","xlsx","xls"])
    if uploaded:
        try:
            df = pd.read_csv(uploaded) if uploaded.name.endswith(".csv") else pd.read_excel(uploaded)
            st.session_state.df = df
            st.session_state.filename = uploaded.name
            st.session_state.phase = "configure"
            st.rerun()
        except Exception as e:
            st.error(f"Could not read file: {e}")


# ── PHASE: CONFIGURE ──────────────────────────────────────────────────────────
elif st.session_state.phase == "configure":
    df = st.session_state.df
    st.markdown("# Configure Analysis")

    col1, col2 = st.columns([1.1, 1], gap="large")
    with col1:
        st.markdown(f"**📄 {st.session_state.filename}** — {df.shape[0]:,} rows × {df.shape[1]} cols")
        st.dataframe(df.head(10), width='stretch', height=260)

    with col2:
        target = st.selectbox("🎯 Target variable (dependent)", df.columns.tolist())

        methods = [
            "Linear Regression",
            "Ridge Regression (L2 Regularization)",
            "Lasso Regression (L1 Regularization)",
            "ElasticNet Regression (L1 + L2 Regularization)",
            "Logistic Regression",
            "Regularized Logistic Regression (L1 / L2)",
            "Decision Tree",
            "Random Forest",
            "Gradient Boosting",
            "K-Means Clustering",
            "PCA + Dimensionality Reduction",
            "Time Series Forecasting (ARIMA)",
        ]
        method = st.selectbox("⚙️ Analysis method", methods)
        extra = st.text_area("Additional instructions (optional)",
                             placeholder="e.g. 'treat col X as categorical', 'use 70/30 split'…",
                             height=80)

        st.markdown("---")
        if st.button("🚀 Launch Multi-Agent Pipeline", width='stretch'):
            if not st.session_state.api_key:
                st.error("Enter your OpenAI API key in the sidebar.")
            else:
                st.session_state.target_col = target
                st.session_state.method = method
                st.session_state.extra = extra
                st.session_state.phase = "generating"
                st.rerun()


# ── PHASE: GENERATING (LangGraph runs, code generated) ───────────────────────
elif st.session_state.phase == "generating":
    st.markdown("# 🧠 Orchestrator is Planning…")

    with st.spinner("Running LangGraph multi-agent pipeline to generate your analysis steps…"):
        try:
            # Import here to avoid issues if deps not installed at startup
            from graph import stream_graph

            df_info = df_info_str(st.session_state.df)
            steps_collected = []
            orch_log = []
            plan = []

            progress = st.empty()
            log_area = st.empty()

            for node_name, state_update in stream_graph(
                api_key=st.session_state.api_key,
                df_info=df_info,
                target_col=st.session_state.target_col,
                method=st.session_state.method,
                extra_instructions=st.session_state.extra,
            ):
                # Collect steps from sub-agents
                if "steps" in state_update:
                    steps_collected.extend(state_update["steps"])

                # Collect orchestrator log
                if "orchestrator_log" in state_update:
                    orch_log.extend(state_update["orchestrator_log"])

                # Collect plan
                if "plan" in state_update and state_update["plan"]:
                    plan = state_update["plan"]

                # Update live display
                active = state_update.get("active_agent", "")
                meta = AGENT_META.get(active, {})
                label = meta.get("label", active) if meta else active
                progress.markdown(
                    f"<div style='color:var(--accent);font-family:IBM Plex Mono,monospace;font-size:.85rem'>"
                    f"Node: <b>{node_name}</b> → Active: <b>{label or 'Orchestrator'}</b>"
                    f"</div>",
                    unsafe_allow_html=True
                )
                if orch_log:
                    log_html = "<div class='orch-log'>" + "".join(
                        f"<div class='orch-line'>{l}</div>" for l in orch_log[-8:]
                    ) + "</div>"
                    log_area.markdown(log_html, unsafe_allow_html=True)

            # Store results
            st.session_state.steps = steps_collected
            st.session_state.orch_log = orch_log
            st.session_state.plan = plan
            st.session_state.current_step = 0
            st.session_state.exec_globals = {
                "__builtins__": __builtins__,
                "df": st.session_state.df.copy(),
                "pd": pd,
            }
            st.session_state.graph_generated = True
            st.session_state.phase = "reviewing"
            st.rerun()

        except Exception as e:
            st.error(f"Pipeline generation failed: {e}")
            st.code(traceback.format_exc())
            if st.button("← Back to Configure"):
                st.session_state.phase = "configure"
                st.rerun()


# ── PHASE: REVIEWING (human-in-the-loop step execution) ──────────────────────
elif st.session_state.phase == "reviewing":
    steps = st.session_state.steps
    current = st.session_state.current_step

    # Header
    st.markdown("# 🔬 Review & Execute Pipeline")
    st.markdown(
        f"<p style='color:var(--muted)'>Target: <b style='color:var(--accent2)'>{st.session_state.target_col}</b> &nbsp;·&nbsp; "
        f"Method: <b style='color:var(--accent2)'>{st.session_state.method}</b></p>",
        unsafe_allow_html=True
    )

    # Pipeline visualizer
    st.markdown(pipeline_viz(steps, current), unsafe_allow_html=True)

    # Two-column layout: steps left, orchestrator log right
    col_steps, col_log = st.columns([2, 1], gap="large")

    with col_log:
        st.markdown("#### 🧠 Orchestrator Log")
        log_lines = st.session_state.orch_log
        log_html = "<div class='orch-log'>" + "".join(
            f"<div class='orch-line'>{l}</div>" for l in log_lines
        ) + "</div>"
        st.markdown(log_html, unsafe_allow_html=True)

        # Agent status summary
        st.markdown("#### Agent Status")
        for i, s in enumerate(steps):
            st_val = s.get("status","pending")
            meta = AGENT_META.get(s["agent"], {"label":s["agent"],"icon":"●","color":"var(--muted)"})
            color = meta["color"]
            icon = {"done":"✅","error":"❌","active":"⚡","waiting":"⏳"}.get(st_val, "○")
            st.markdown(
                f'<div style="display:flex;justify-content:space-between;align-items:center;'
                f'padding:4px 0;border-bottom:1px solid var(--border)">'
                f'<span style="font-size:.8rem;color:{color}">{meta["icon"]} {meta["label"]}</span>'
                f'<span style="font-size:.78rem">{icon} {badge(st_val)}</span>'
                f'</div>',
                unsafe_allow_html=True
            )

    with col_steps:
        for i, step in enumerate(steps):
            status = step.get("status", "pending")
            meta = AGENT_META.get(step["agent"], {"label": step["agent"], "icon": "●", "color": "var(--muted)"})
            color = meta["color"]

            card_cls = "agent-card " + ("active" if i == current else status if status in ("done","error","waiting") else "")

            st.markdown(f"""
            <div class="{card_cls}">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:.3rem">
                    <span style="font-family:'IBM Plex Mono',monospace;font-size:.9rem;font-weight:700;color:{color}">
                        {meta['icon']} Step {i+1} · {step['title']}
                    </span>
                    {badge(status)}
                </div>
                <p style="color:var(--muted);font-size:.8rem;margin:0">{step.get('description','')}</p>
                <p style="color:var(--muted);font-size:.72rem;margin:.3rem 0 0">
                    Agent: <b style="color:{color}">{meta['label']} Agent</b>
                </p>
            </div>
            """, unsafe_allow_html=True)

            if status in ("done","error") or i == current:
                with st.expander(
                    f"{'📋 View results' if status=='done' else '👀 Review & Approve'} — {step['title']}",
                    expanded=(i == current and status not in ("done",))
                ):
                    st.code(step["code"], language="python")

                    if status == "done":
                        render_output(step.get("output",""))

                    elif i == current:
                        edited = st.text_area(
                            "Edit code if needed:",
                            value=step["code"],
                            height=220,
                            key=f"edit_{i}"
                        )

                        bcol1, bcol2, bcol3 = st.columns([1,1,1])
                        with bcol1:
                            st.markdown('<div class="btn-approve">', unsafe_allow_html=True)
                            if st.button("✅ Approve & Run", key=f"run_{i}", width='stretch'):
                                steps[i]["code"] = edited
                                steps[i]["status"] = "active"
                                ok, out = run_code(edited)
                                steps[i]["output"] = out
                                steps[i]["status"] = "done" if ok else "error"
                                st.session_state.steps = steps
                                if ok:
                                    if current + 1 < len(steps):
                                        st.session_state.current_step = current + 1
                                    else:
                                        # All done → generate report
                                        st.session_state.phase = "report_gen"
                                st.rerun()
                            st.markdown("</div>", unsafe_allow_html=True)

                        with bcol2:
                            st.markdown('<div class="btn-danger">', unsafe_allow_html=True)
                            if st.button("🔄 Regenerate", key=f"regen_{i}", width='stretch'):
                                with st.spinner(f"Re-asking {meta['label']} Agent…"):
                                    from sub_agents import AGENT_REGISTRY
                                    result = AGENT_REGISTRY[step["agent"]](
                                        {
                                            "df_info": df_info_str(st.session_state.df),
                                            "target_col": st.session_state.target_col,
                                            "method": st.session_state.method,
                                            "extra_instructions": st.session_state.extra,
                                        },
                                        st.session_state.api_key
                                    )
                                    if result.get("steps"):
                                        steps[i]["code"] = result["steps"][0]["code"]
                                        st.session_state.steps = steps
                                st.rerun()
                            st.markdown("</div>", unsafe_allow_html=True)

                        with bcol3:
                            if st.button("⏭ Skip", key=f"skip_{i}", width='stretch'):
                                steps[i]["status"] = "done"
                                steps[i]["output"] = "(skipped by user)"
                                st.session_state.steps = steps
                                if current + 1 < len(steps):
                                    st.session_state.current_step = current + 1
                                else:
                                    st.session_state.phase = "report_gen"
                                st.rerun()

                    if status == "error":
                        st.error("⚠️ Execution failed. Edit the code above and re-approve, or click Regenerate.")

    st.session_state.steps = steps


# ── PHASE: REPORT GENERATION ──────────────────────────────────────────────────
elif st.session_state.phase == "report_gen":
    st.markdown("# 📝 Generating Final Report…")
    with st.spinner("Report Agent is synthesising all results…"):
        try:
            from agents.report_writer import generate_final_report
            report = generate_final_report(
                st.session_state.steps,
                st.session_state.target_col,
                st.session_state.method,
                st.session_state.api_key,
            )
            st.session_state.report = report
            st.session_state.phase = "done"
            st.rerun()
        except Exception as e:
            st.error(f"Report generation failed: {e}")
            st.session_state.phase = "done"
            st.rerun()


# ── PHASE: DONE ───────────────────────────────────────────────────────────────
elif st.session_state.phase == "done":
    st.markdown("# 🎉 Analysis Complete")
    st.success("All agents have completed their tasks successfully!")

    tabs = st.tabs(["📝 Final Report", "🔍 Pipeline Steps", "🧠 Orchestrator Log", "💾 Export"])

    with tabs[0]:
        if st.session_state.report:
            st.markdown(f"<div class='report-wrap'>{st.session_state.report}</div>", unsafe_allow_html=True)
        else:
            st.warning("Report could not be generated.")

    with tabs[1]:
        for i, step in enumerate(st.session_state.steps):
            meta = AGENT_META.get(step["agent"], {"label":step["agent"],"icon":"●","color":"var(--muted)"})
            with st.expander(f"{meta['icon']} Step {i+1} · {step['title']} — {meta['label']} Agent"):
                st.code(step["code"], language="python")
                if step.get("output"):
                    render_output(step["output"])

    with tabs[2]:
        log_html = "<div class='orch-log' style='max-height:500px'>" + "".join(
            f"<div class='orch-line'>{l}</div>" for l in st.session_state.orch_log
        ) + "</div>"
        st.markdown(log_html, unsafe_allow_html=True)

    with tabs[3]:
        col1, col2 = st.columns(2)
        with col1:
            full_script = "# ML Analyst v2 — Generated Analysis\n# LangGraph Multi-Agent Pipeline\n\n"
            for step in st.session_state.steps:
                meta = AGENT_META.get(step["agent"], {"label": step["agent"]})
                full_script += f"# ════ {meta['label']} Agent: {step['title']} ════\n"
                full_script += step["code"] + "\n\n"
            st.download_button("⬇️ Python Script", full_script,
                               file_name="ml_analysis_multiagent.py", mime="text/plain",
                               width='stretch')
        with col2:
            if st.session_state.report:
                import re
                md_report = re.sub(r"<[^>]+>", " ", st.session_state.report)
                st.download_button("⬇️ Report (Markdown)", md_report,
                                   file_name="analysis_report.md", mime="text/markdown",
                                   width='stretch')
