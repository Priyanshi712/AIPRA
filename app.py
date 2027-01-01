import sys
from streamlit.web import cli as stcli
from streamlit.runtime import exists as st_runtime_exists

# Auto-launch via 'streamlit run' if invoked directly with 'python app.py'
if __name__ == "__main__" and not st_runtime_exists():
    sys.argv = ["streamlit", "run", sys.argv[0]]
    sys.exit(stcli.main())

import os
import re
import base64
import urllib.parse
from PIL import Image
import streamlit as st
import time
from datetime import datetime
from html import escape
from agent import run_research_agent
from llm import get_gemini_api_key
from Voice_Input import get_voice_query
from Image_input import get_image_query

_ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets")
_LOGO_PATH = os.path.join(_ASSETS_DIR, "logo_square.png")


def get_page_icon():
    if os.path.exists(_LOGO_PATH):
        try:
            return Image.open(_LOGO_PATH)
        except Exception:
            pass
    return "◆"


def get_logo_data_uri():
    if os.path.exists(_LOGO_PATH):
        try:
            with open(_LOGO_PATH, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("utf-8")
                return f"data:image/png;base64,{encoded}"
        except Exception:
            pass
    return ""


LOGO_DATA_URI = get_logo_data_uri()
LOGO_HTML = f'<img src="{LOGO_DATA_URI}" alt="Logo" />' if LOGO_DATA_URI else "◆"


def render_html(content, **kwargs):
    if hasattr(st, "html"):
        st.html(content)
    else:
        # In Streamlit versions without st.html (<1.33), st.markdown(unsafe_allow_html=True)
        # interprets 4+ space indentation after blank lines as Markdown code blocks.
        # Stripping leading/trailing whitespace per line and removing empty lines ensures
        # the entire string is parsed as an unbroken HTML block.
        cleaned_lines = [line.strip() for line in str(content).splitlines() if line.strip()]
        cleaned_content = "\n".join(cleaned_lines)
        st.markdown(cleaned_content, unsafe_allow_html=True)



# ============================================================
# PAGE CONFIG
# ============================================================

st.set_page_config(
    page_title="AIPRA",
    page_icon=get_page_icon(),
    layout="wide",
    initial_sidebar_state="auto"
)


# ============================================================
# SESSION STATE
# ============================================================

if "research_history" not in st.session_state:
    st.session_state.research_history = []

if "favorites" not in st.session_state:
    st.session_state.favorites = {}

if "total_queries" not in st.session_state:
    st.session_state.total_queries = 0

if "milestones" not in st.session_state:
    st.session_state.milestones = []

if "last_result" not in st.session_state:
    st.session_state.last_result = None

if "last_query" not in st.session_state:
    st.session_state.last_query = ""


# ============================================================
# HELPERS
# ============================================================

def get_level():
    q = st.session_state.total_queries

    if q == 0:
        return "Ready"
    elif q < 5:
        return "Scholar"
    elif q < 10:
        return "Researcher"
    elif q < 20:
        return "Expert"
    else:
        return "Master"


def format_time(seconds):
    if seconds < 60:
        return f"{int(seconds)}s"
    return f"{seconds / 60:.1f}m"


def set_question(question="", result=None):
    st.session_state.aipra_input_mode = "✍️ Type"
    st.session_state.research_question = question
    st.session_state.last_result = result
    st.session_state.last_query = question if result else ""


def clear_history():
    st.session_state.research_history = []
    st.session_state.favorites = {}
    st.session_state.total_queries = 0
    st.session_state.milestones = []
    set_question()


def toggle_favorite(result):
    favorites = st.session_state.favorites
    question = result["query"]
    if question in favorites:
        del favorites[question]
    else:
        favorites[question] = result


def icon(name):
    paths = {
        "workspace": "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
        "download": "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
        "code": "m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16",
        "history": "M3 11a9 9 0 1 1 2 7M3 5v6h6m3-4v5l3 2",
        "spark": "M10 4c1 7 2 8 9 9-7 1-8 2-9 9-1-7-2-8-9-9 7-1 8-2 9-9ZM19 1v6m-3-3h6",
        "edit": "M13 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8M16 5l3 3m-9 9-4 1 1-4L18 3q1-1 2 0l1 1q1 1 0 2z",
    }
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="#91b5ff" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round">'
           f'<path d="{paths[name]}"/></svg>')
    encoded = base64.b64encode(svg.encode()).decode("ascii")
    return f'<img width="18" height="18" alt="" src="data:image/svg+xml;base64,{encoded}"/>'


with open(os.path.join(_ASSETS_DIR, "workspace.css"), encoding="utf-8") as stylesheet:
    render_html(f"<style>{stylesheet.read()}</style>")
with open(os.path.join(_ASSETS_DIR, "engine.svg"), "rb") as graphic:
    engine_uri = "data:image/svg+xml;base64," + base64.b64encode(graphic.read()).decode("ascii")


with st.sidebar:
    render_html(f'<div class="sidebar-logo">{LOGO_HTML} AIPRA</div>')
    st.button("＋  New research", key="new_research", use_container_width=True, on_click=set_question)
    if st.session_state.favorites:
        render_html('<div class="side-title">Session favorites</div>')
        for idx, (question, saved) in enumerate(st.session_state.favorites.items()):
            st.button(question, key=f"past_saved_{idx}", on_click=set_question,
                      args=(question, saved), use_container_width=True)
    render_html(f'<div class="side-title">{icon("history")} Recent research</div>')
    history = st.session_state.research_history
    if history:
        for idx, entry in enumerate(reversed(history[-6:])):
            label = entry["query"]
            st.button(label[:56] + ("…" if len(label) > 56 else ""), key=f"past_{idx}",
                      help=entry["timestamp"], on_click=set_question,
                      args=(label, entry.get("result")), use_container_width=True)
        clear_label = "Clear history and favorites" if st.session_state.favorites else "Clear history"
        st.button(clear_label, key="clear_history", on_click=clear_history)
    else:
        render_html('<p class="muted">Your recent questions will appear here.</p>')

    total_findings = sum(entry["findings"] for entry in history)
    render_html(f"""
        <div class="side-stats">
            <div class="side-title">Session stats</div>
            <div>Questions <b>{st.session_state.total_queries}</b></div>
            <div>Findings <b>{total_findings}</b></div>
            <div>Level <b>{get_level()}</b></div>
        </div>""")
    with st.expander("AI settings"):
        st.text_input("Gemini API Key", key="gemini_api_key", type="password",
                      placeholder="Optional session key",
                      help="Leave blank to use the server configuration. A key entered here applies only to your session.")
        st.caption("Gemini configured" if get_gemini_api_key() else "Using web excerpts")


render_html(f"""
    <div class="topbar">
        <div class="crumb">{icon("workspace")} <span>Workspace</span><i>/</i><b class="desktop-crumb">Research</b><b class="mobile-crumb">AIPRA</b></div>
        <div class="top-actions">
            <a href="https://github.com/Priyanshi712/AIPRA" target="_blank" rel="noopener noreferrer" aria-label="GitHub">{icon("code")} GitHub</a>
            <a href="https://github.com/Priyanshi712/AIPRA/archive/refs/heads/main.zip" aria-label="Download code">{icon("download")} <span>Download code</span></a>
        </div>
    </div>
    <div class="hero">
        <h1>Research, <span>without the noise.</span></h1>
        <p>Ask a question and explore the evidence behind the answer.</p>
    </div>
""")

composer, engine = st.columns([1.62, 1], gap="medium")
with engine:
    render_html(f"""
        <div class="agent-card">
            <div class="engine-heading"><b>AIPRA Engine</b><span><i></i> Ready</span></div>
            <img class="engine-art" src="{engine_uri}" alt=""/>
            <div class="engine-steps">Plan <i></i> Search <i></i> Analyze <i></i> Synthesize</div>
            <div class="agent-metrics">
                <div><b>{st.session_state.total_queries}</b>Queries</div>
                <div><b>{get_level()}</b>Level</div>
                <div><b>{len(st.session_state.milestones)}</b>Milestones</div>
            </div>
        </div>
    """)

with composer:
    render_html(f'<div class="query-title">{icon("edit")} New research</div>')
    input_mode = st.radio(
        "Input method", ["✍️ Type", "🎤 Voice", "📷 Image"],
        format_func=lambda option: option.split(" ", 1)[1], horizontal=True,
        label_visibility="collapsed", key="aipra_input_mode"
    )

    query = ""

    if input_mode == "✍️ Type":

        query = st.text_input(
            "Research question",
            placeholder="What would you like to understand?",
            label_visibility="collapsed",
            key="research_question"
        )

    elif input_mode == "🎤 Voice":

        voice_text = get_voice_query()

        query = st.text_input(
            "Research question",
            value=voice_text or "",
            placeholder="Your transcribed question will appear here — feel free to edit.",
            label_visibility="collapsed",
            key="research_question_voice"
        )

    else:  # 📷 Image

        image_text = get_image_query()

        query = st.text_input(
            "Research question",
            value=image_text or "",
            placeholder="Text extracted from your image will appear here — feel free to edit.",
            label_visibility="collapsed",
            key="research_question_image"
        )

    c1, c2 = st.columns([1, 1.2], gap="medium")
    with c1:
        depth = st.selectbox("Research depth", ["Quick", "Standard", "Deep"], index=1)
    with c2:
        num_sources = st.slider("Evidence sources", min_value=3, max_value=10, value=6)
    search_button = st.button("Analyze  →", key="analyze", type="primary", use_container_width=True)


if not query.strip() and input_mode == "✍️ Type":
    render_html(f'<div class="examples-title">{icon("spark")} Try a question</div>')
    examples = [
        "How did Vera Rubin find evidence for dark matter?",
        "How does RAG reduce AI hallucinations?",
        "Why do leaves change color in autumn?",
    ]
    for i, (column, example) in enumerate(zip(st.columns(3, gap="small"), examples)):
        column.button(example, key=f"example_{i}", use_container_width=True,
                      on_click=set_question, args=(example,))


if search_button:
    if not query.strip():
        st.warning("Please enter a research question first.")
    else:
        st.session_state.last_result = None
        start_time = time.time()
        try:
            with st.spinner("Searching sources and checking the evidence…"):
                result = run_research_agent(query, depth=depth, num_sources=num_sources)
        except Exception as e:
            st.error(f"Research failed: {e}")
            st.stop()

        result["elapsed"] = format_time(time.time() - start_time)

        st.session_state.last_result = result
        st.session_state.last_query = result["query"]
        st.session_state.total_queries += 1

        findings = result.get("findings", [])
        sources = result.get("sources", [])

        # ----------------------------------------------------
        # MILESTONES
        # ----------------------------------------------------

        milestone_labels = {
            1: "First research",
            5: "Five queries",
            10: "Ten queries",
            20: "Twenty queries"
        }

        if st.session_state.total_queries in milestone_labels:

            label = milestone_labels[
                st.session_state.total_queries
            ]

            if label not in st.session_state.milestones:

                st.session_state.milestones.append(label)

        # ----------------------------------------------------
        # HISTORY
        # ----------------------------------------------------

        st.session_state.research_history.append(
            {
                "query": query.strip(),
                "result": result,
                "timestamp": datetime.now().strftime(
                    "%d %b, %H:%M"
                ),
                "findings": len(findings)
            }
        )
        if len(st.session_state.research_history) > 6:
            st.session_state.research_history[-7].pop("result", None)
        st.rerun()


# ============================================================
# DISPLAY RESULTS
# ============================================================

if st.session_state.last_result is not None and query.strip() == st.session_state.last_result["query"]:

    result = st.session_state.last_result

    findings = result.get("findings", [])
    sources = result.get("sources", [])

    summary = result.get(
        "summary",
        "No summary was generated."
    )
    detailed_analysis = result.get("detailed_analysis", "")
    source_comparison = result.get("source_comparison", "")
    conclusion = result.get("conclusion", "")
    elapsed = result.get("elapsed")
    target = result.get("source_target", num_sources)
    source_count = f"{len(sources)} of {target}" if target != len(sources) else str(len(sources))

    # Helper to style paragraphs and interactive citations
    def format_synthesis_html(text: str, sources_list: list) -> str:
        if not text:
            return "<p>No synthesis generated.</p>"
        def render_citations(match):
            links = []
            for number in match[1].split(","):
                idx = int(number)
                if not 1 <= idx <= len(sources_list):
                    return match[0]
                source = sources_list[idx - 1]
                url = escape(source["url"])
                title = escape(source["title"])
                links.append(f"<a href='{url}' target='_blank' title='{title}' style='color:#5f8fff; background:rgba(95,143,255,0.14); padding:2px 7px; border-radius:5px; text-decoration:none; font-weight:600; font-size:12px; margin:0 3px;'>[{idx}]</a>")
            return "".join(links)

        formatted_paras = []
        for paragraph in text.split("\n\n"):
            p = re.sub(r"\*\*(.*?)\*\*", r"<strong>\1</strong>", escape(paragraph.strip()))
            p = re.sub(r"\[(\d{1,4}(?:\s*,\s*\d{1,4})*)\]", render_citations, p)
            formatted_paras.append(f"<p style='margin-bottom:14px; line-height:1.85;'>{p}</p>")
        return "".join(formatted_paras)

    # --------------------------------------------------------
    # RESULT HEADER
    # --------------------------------------------------------

    render_html(
        f"""
        <div class="results-header">

            <div class="results-title">
                Research output
            </div>

            <div class="results-count">
                {len(findings)} {"finding" if len(findings) == 1 else "findings"} &middot;
                {source_count} sources &middot; {result["depth"]}{" &middot; " + elapsed if elapsed else ""}
            </div>

        </div>
        """,
        unsafe_allow_html=True
    )

    # --------------------------------------------------------
    # EXECUTIVE SUMMARY & SYNTHESIS
    # --------------------------------------------------------

    formatted_summary = format_synthesis_html(summary, sources)
    answer_label = {
        "gemini": "Answer from Gemini",
        "search": "Search summary",
        "excerpts": "Source excerpt",
        "insufficient": "Evidence check",
    }.get(result.get("method"), "Executive Synthesis")

    render_html(
        f"""
        <div class="summary-card">

            <div class="summary-query">
                Research Question
            </div>

            <div style="
                color:#e8edf5;
                font-size:16px;
                font-weight:600;
                margin-bottom:20px;
                line-height:1.5;
            ">
                {escape(result["query"])}
            </div>

            <div class="summary-query">
                {answer_label}
            </div>

            <div class="summary-text" style="color:#cbd2dc; font-size:14.5px;">
                {formatted_summary}
            </div>

        </div>
        """,
        unsafe_allow_html=True
    )

    # --------------------------------------------------------
    # KEY FINDINGS
    # --------------------------------------------------------

    if findings:
        label = "Source excerpts" if result.get("method") in ("search", "excerpts") else "Key findings"
        render_html(f'<div class="results-header"><div class="results-title">{label}</div></div>')

        for i, finding in enumerate(findings, 1):

            render_html(
                f"""
                <div class="finding">

                    <div class="finding-number">
                        {i:02d}
                    </div>

                    <div class="finding-text" style="line-height:1.75; font-size:13.5px; color:#d4dce7;">
                        {format_synthesis_html(finding, sources)}
                    </div>

                </div>
                """,
                unsafe_allow_html=True
            )

    elif sources:
        render_html(
            """
            <div class="summary-card" style="border-left: 3px solid #ffaa44; margin-bottom:25px;">
                <div style="color:#ffaa44; font-weight:600; font-size:14px; margin-bottom:6px;">
                    No additional findings
                </div>
                <div style="color:#9aa6b7; font-size:13px; line-height:1.6;">
                    See the answer above and the sources below for the available evidence.
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

    # --------------------------------------------------------
    # DETAILED ANALYSIS & CROSS-SOURCE PERSPECTIVES (EXPANDABLE)
    # --------------------------------------------------------

    if sources and (detailed_analysis or source_comparison or conclusion != summary):
        with st.expander("Evidence and limitations", expanded=result["depth"] in ("Deep", "Deep Analysis")):
            if detailed_analysis and detailed_analysis != summary:
                st.markdown(detailed_analysis)
            if source_comparison:
                st.markdown("### Source comparison")
                st.markdown(source_comparison)
            if conclusion and conclusion != summary:
                st.markdown("### Conclusion")
                st.markdown(conclusion)

    # --------------------------------------------------------
    # ACTION CONTROLS & EXPORT
    # --------------------------------------------------------

    col1, col2, col3 = st.columns(3)
    
    with col1:
        if st.button("View text to copy", use_container_width=True):
            clean_findings_text = "\n".join(
                f"{i}. " + re.sub(r"<.*?>", "", str(f))
                for i, f in enumerate(findings, 1)
            )
            clean_sources_text = "\n".join(
                f"[{i}] {s.get('title')} ({s.get('url')})"
                for i, s in enumerate(sources, 1)
            )
            export_doc = f"""# AIPRA Research Brief
**Query:** {result["query"]}
**Depth:** {result["depth"]}
**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}

## Executive Summary
{summary}

## Key Findings
{clean_findings_text}

## Detailed Analysis
{detailed_analysis}

## Cross-Source Comparison & Limitations
{source_comparison}

## Conclusion
{conclusion}

## References
{clean_sources_text}
"""
            st.code(export_doc, language="markdown")

    with col2:
        clean_findings_text = "\n".join(
            f"{i}. " + re.sub(r"<.*?>", "", str(f))
            for i, f in enumerate(findings, 1)
        )
        clean_sources_text = "\n".join(
            f"[{i}] {s.get('title')} ({s.get('url')})"
            for i, s in enumerate(sources, 1)
        )
        download_doc = f"""# AIPRA Research Report
**Research Question:** {result["query"]}
**Depth:** {result["depth"]}
**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

## Executive Summary
{summary}

## Key Findings
{clean_findings_text}

## Detailed Analysis
{detailed_analysis}

## Source Comparison & Limitations
{source_comparison}

## Conclusion
{conclusion}

## Sources
{clean_sources_text}
"""
        st.download_button(
            label="Download report (.md)",
            data=download_doc,
            file_name=f"AIPRA_Research_{datetime.now().strftime('%Y%m%d_%H%M')}.md",
            mime="text/markdown",
            use_container_width=True
        )

    with col3:
        saved = result["query"] in st.session_state.favorites
        st.button("Remove favorite" if saved else "☆ Add favorite", key="favorite",
                  help="Favorites last for this session.", on_click=toggle_favorite,
                  args=(result,), use_container_width=True)

    # --------------------------------------------------------
    # EVIDENCE & RESEARCH SOURCES
    # --------------------------------------------------------

    if sources:

        render_html(
            """
            <div class="results-header" style="margin-top:30px;">

                <div class="results-title">
                    Evidence & sources
                </div>



            </div>
            """,
            unsafe_allow_html=True
        )

        for idx, source in enumerate(sources[:10], 1):

            url = source.get("url", "#")
            title = source.get("title", "Untitled Source")
            snippet = source.get("snippet", "")
            is_extracted = source.get("is_page_extracted", False)
            
            # Domain extraction
            try:
                domain = urllib.parse.urlparse(url).netloc.replace("www.", "")
            except Exception:
                domain = "Web Source"

            badge_html = (
                '<span style="background:rgba(40,200,100,0.15); color:#48d28a; font-size:10px; padding:2px 8px; border-radius:6px; border:1px solid rgba(40,200,100,0.25); font-weight:600; margin-left:8px;">PAGE EXCERPT</span>'
                if is_extracted
                else '<span style="background:rgba(255,255,255,0.06); color:#8c99aa; font-size:10px; padding:2px 8px; border-radius:6px; margin-left:8px;">SEARCH SNIPPET</span>'
            )

            render_html(
                f"""
                <a
                    href="{escape(url)}"
                    target="_blank"
                    class="source-card"
                >

                    <div class="source-top">

                        <div>

                            <div class="source-number">
                                SOURCE {idx:02d} · <span style="color:#5f8fff;">{escape(domain)}</span> {badge_html}
                            </div>

                            <div class="source-title" style="margin-top:6px;">
                                {escape(title)}
                            </div>

                            <div class="source-url">
                                {escape(url)}
                            </div>

                        </div>

                        <div style="
                            color:#8c99aa;
                            font-size:16px;
                        ">
                            ↗
                        </div>

                    </div>

                    <div class="source-snippet">
                        {escape(snippet[:280])}
                    </div>

                </a>
                """,
                unsafe_allow_html=True
            )



# ============================================================
# FOOTER
# ============================================================

render_html('<div class="workspace-foot">AIPRA &nbsp;·&nbsp; Check the linked sources before relying on an answer.</div>')
