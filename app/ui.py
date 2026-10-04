"""Look and navigation shared by every page — APP-01 (owner: Divyansh).

One place for: the page registry (what each page is for, who may open it, where it sits in the sidebar),
the colours, the sidebar, the page header and the Overview cards. `common.role_switcher()` calls into this
module, and every page calls `role_switcher()` first, so every page gets the same theme and sidebar
(including the Ask page, without any change to it).

Colours: a deep crimson and burgundy on white and warm greys, close to the bank's own palette. Kept here as
CSS custom properties; .streamlit/config.toml mirrors the main ones for Streamlit's own widgets.
"""

from __future__ import annotations

import html
from dataclasses import dataclass
from pathlib import Path

import streamlit as st
from streamlit.errors import StreamlitAPIException

APP_NAME = "Compass Collections 360"


@dataclass(frozen=True)
class AppPage:
    key: str  # the name used in config/roles.yaml `app_pages`
    path: str  # relative to app/Home.py, as st.page_link wants it
    label: str
    icon: str
    section: str | None
    purpose: str  # one sentence: what the page is for
    can_do: tuple[str, ...] = ()  # what a person can do there
    cta: str = ""  # the button on the Overview card


PAGES: tuple[AppPage, ...] = (
    AppPage(
        "Home", "Home.py", "Overview", ":material/home:", None,
        "What the system does, what is waiting for you, and where to find each part of it.",
    ),
    AppPage(
        "CaseQueue", "pages/3_Case_Queue.py", "Case queue", ":material/checklist:", "Daily work",
        "Decide the next action on each case, highest value first.",
        (
            "See the recommended action, channel and time, with the reasons behind it",
            "Approve, modify or override it; a reason is always recorded",
            "Hardship and conflict cases are kept in their own queue",
        ),
        cta="Open the case queue",
    ),
    AppPage(
        "Customer360", "pages/2_Customer360.py", "Customer 360", ":material/person_search:", "Daily work",
        "One customer across the CRM, cards, lending and core banking, with the contact rules first.",
        (
            "Find a customer by case, customer ID, golden ID or account",
            "See every source record and how sure the match is",
            "Products, open cases, hardship evidence and related people",
        ),
        cta="Find a customer",
    ),
    AppPage(
        "Reviews", "pages/4_Reviews.py", "Review queues", ":material/balance:", "Review and oversight",
        "The cases and records that need a second look from a person.",
        (
            "Contradictions: what the customer said against what their money shows",
            "Hardship cases and the programme each one is offered",
            "Identity pairs the matcher was unsure about: merge or keep apart",
        ),
        cta="Open the review queues",
    ),
    AppPage(
        "Trust", "pages/5_Trust.py", "Trust and governance", ":material/verified_user:", "Review and oversight",
        "How the system behaves, how it was checked, and what it costs.",
        (
            "Contract gate, data quality and identity match reports",
            "Guardrails, model cards, evaluation and fairness",
            "Features and drift, benchmark score, AI usage and cost",
        ),
        cta="See trust and governance",
    ),
    AppPage(
        "Ask", "pages/1_Ask.py", "Ask the data", ":material/forum:", "Insight",
        "Ask in plain English; every answer shows the SQL or the sources it came from.",
        (
            "Portfolio metrics, rankings and what drives them",
            "Policy questions answered with the document and section",
            "Out-of-scope or unsafe questions refused, with the reason",
        ),
        cta="Ask a question",
    ),
)
SECTIONS: tuple[str, ...] = ("Daily work", "Review and oversight", "Insight")
_BY_KEY = {p.key: p for p in PAGES}
_BY_FILE = {Path(p.path).name: p for p in PAGES}


def page(key: str) -> AppPage:
    return _BY_KEY[key]


def page_for_file(filename: str | None) -> AppPage | None:
    """The registry entry for a page script, from its file name (e.g. '3_Case_Queue.py')."""
    return _BY_FILE.get(Path(filename).name) if filename else None


def allowed(key: str, role: str, roles_cfg: dict) -> bool:
    return key == "Home" or key in roles_cfg.get(role, {}).get("app_pages", [])


def roles_with_access(key: str, roles_cfg: dict) -> list[str]:
    """Labels of the roles that may open a page, in config order."""
    return [cfg["label"] for cfg in roles_cfg.values() if key in cfg.get("app_pages", [])]


def who_label(role: str, roles_cfg: dict, user: dict | None) -> str:
    """'Team lead · AG-5222 · CGY-LATE-3', or 'Auditor / model risk · whole portfolio'."""
    label = roles_cfg.get(role, {}).get("label", role)
    user = user or {}
    if user.get("agent_id"):
        return " · ".join(x for x in (label, user["agent_id"], user.get("team_id")) if x)
    scope = roles_cfg.get(role, {}).get("scope")
    return f"{label} · whole portfolio" if scope == "portfolio" else label


# ---------------------------------------------------------------------------
# theme
# ---------------------------------------------------------------------------
CSS = """
<style>
:root {
  --cc-red: #A6192E; --cc-burgundy: #7A1C2E; --cc-rose: #FBEFF1; --cc-rose-line: #F1CDD4;
  --cc-ink: #2B2826; --cc-muted: #6B6461; --cc-faint: #8A817D;
  --cc-panel: #F6F4F3; --cc-line: #E3DDDA; --cc-ok: #2E7D4F; --cc-warn: #A15C12;
}
[data-testid="stDecoration"] { background: var(--cc-red); height: 3px; }
[data-testid="stHeader"] { background: rgba(255,255,255,0.92); }
[data-testid="stSidebarNav"] { display: none; }
section[data-testid="stSidebar"] { background: var(--cc-panel); border-right: 1px solid var(--cc-line); }
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { padding-top: 0.75rem; }
.block-container { padding-top: 3.6rem; padding-bottom: 3rem; }
[data-testid="stAppDeployButton"], [data-testid="stDeployButton"] { display: none; }

.cc-brand { display: flex; gap: 10px; align-items: center; background: var(--cc-burgundy); color: #fff;
  border-radius: 10px; padding: 12px 14px; margin: 0 0 6px 0; }
.cc-brand-mark { width: 34px; height: 34px; border-radius: 8px; border: 1.5px solid rgba(255,255,255,0.85);
  display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: 0.8rem; letter-spacing: 0.02em; }
.cc-brand-name { font-weight: 700; font-size: 1.02rem; line-height: 1.1; }
.cc-brand-sub { font-size: 0.78rem; opacity: 0.88; }
.cc-navhead { font-size: 0.7rem; letter-spacing: 0.07em; text-transform: uppercase; color: var(--cc-faint);
  margin: 14px 0 2px 6px; font-weight: 600; }
section[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] { border-radius: 6px; padding-top: 2px; padding-bottom: 2px; }
section[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"]:hover { background: var(--cc-rose); }

.cc-eyebrow { color: var(--cc-red); font-weight: 600; font-size: 0.78rem; letter-spacing: 0.07em; text-transform: uppercase; }
.cc-head-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.cc-title { font-size: 2rem; font-weight: 700; color: var(--cc-ink); line-height: 1.2; margin: 2px 0 4px 0; letter-spacing: -0.01em; }
.cc-purpose { color: var(--cc-muted); font-size: 1.05rem; margin: 0 0 6px 0; max-width: 60rem; }
.cc-chip { display: inline-block; background: var(--cc-rose); color: var(--cc-burgundy); border: 1px solid var(--cc-rose-line);
  border-radius: 999px; padding: 3px 11px; font-size: 0.82rem; margin: 0 6px 6px 0; white-space: nowrap; }
.cc-chip-plain { background: #fff; color: var(--cc-muted); border-color: var(--cc-line); }
.cc-section { font-size: 1.15rem; font-weight: 700; color: var(--cc-ink); margin: 1.6rem 0 0.2rem 0; }
.cc-section-sub { color: var(--cc-muted); margin: 0 0 0.6rem 0; }
.cc-card-purpose { color: var(--cc-muted); margin: 2px 0 6px 0; }
.cc-card-list { margin: 0 0 6px 0; padding-left: 1.1rem; color: var(--cc-ink); font-size: 0.93rem; }
.cc-card-list li { margin-bottom: 2px; }
.cc-stat { color: var(--cc-burgundy); font-weight: 600; font-size: 0.92rem; margin: 2px 0 2px 0; }
.cc-locked { color: var(--cc-faint); font-size: 0.88rem; }
[data-testid="stVerticalBlockBorderWrapper"]:has(.cc-locked):not(:has([data-testid="stVerticalBlockBorderWrapper"] .cc-locked)) { background: #FAF9F8; }
[data-testid="stVerticalBlockBorderWrapper"]:has(.cc-locked):not(:has([data-testid="stVerticalBlockBorderWrapper"] .cc-locked)) p,
[data-testid="stVerticalBlockBorderWrapper"]:has(.cc-locked):not(:has([data-testid="stVerticalBlockBorderWrapper"] .cc-locked)) li,
[data-testid="stVerticalBlockBorderWrapper"]:has(.cc-locked):not(:has([data-testid="stVerticalBlockBorderWrapper"] .cc-locked)) .cc-stat,
[data-testid="stVerticalBlockBorderWrapper"]:has(.cc-locked):not(:has([data-testid="stVerticalBlockBorderWrapper"] .cc-locked)) [data-testid="stIconMaterial"] { color: var(--cc-faint); }
.cc-step-num { display: inline-flex; width: 26px; height: 26px; border-radius: 50%; background: var(--cc-red); color: #fff;
  align-items: center; justify-content: center; font-weight: 700; font-size: 0.85rem; margin-right: 8px; }
.cc-step-title { font-weight: 700; color: var(--cc-ink); }
.cc-step-body { color: var(--cc-muted); font-size: 0.93rem; margin: 6px 0 4px 0; }
.cc-footer { color: var(--cc-faint); font-size: 0.82rem; margin-top: 2rem; border-top: 1px solid var(--cc-line); padding-top: 0.8rem; }

[data-testid="stMain"] h1 { color: var(--cc-ink); letter-spacing: -0.01em; }
[data-testid="stMetric"] { background: var(--cc-panel); border: 1px solid var(--cc-line); border-radius: 10px; padding: 12px 16px; }
[data-testid="stMetricLabel"] p { color: var(--cc-muted); font-weight: 600; }
[data-testid="stMetricValue"] { color: var(--cc-ink); }
[data-testid="stVerticalBlockBorderWrapper"] { border-color: var(--cc-line); border-radius: 12px; }
[data-testid="stExpander"] details { border-color: var(--cc-line); border-radius: 10px; }
.stMarkdown [data-testid="stIconMaterial"] { color: var(--cc-red); }
button[data-baseweb="tab"] p { font-weight: 600; }
</style>
"""


def setup_page(current: AppPage | None) -> None:
    """Browser tab title, wide layout and the stylesheet. Called once per page, before anything else is drawn."""
    title = APP_NAME if current is None or current.key == "Home" else f"{current.label} · {APP_NAME}"
    try:
        st.set_page_config(page_title=title, page_icon="🧭", layout="wide", initial_sidebar_state="expanded")
    except StreamlitAPIException:  # a page that already drew something keeps its own settings
        pass
    st.markdown(CSS, unsafe_allow_html=True)


def nav_link(path: str, label: str, icon: str | None = None, *, disabled: bool = False, help: str | None = None) -> None:
    """st.page_link that degrades to plain text when the page cannot be resolved (a page run on its own, as the
    page tests do, has no other pages registered)."""
    try:
        st.page_link(path, label=label, icon=icon, disabled=disabled, help=help)
    except StreamlitAPIException:
        st.caption(label)


def sidebar_brand() -> None:
    st.markdown(
        '<div class="cc-brand"><div class="cc-brand-mark">C360</div>'
        '<div><div class="cc-brand-name">Compass</div><div class="cc-brand-sub">Collections 360</div></div></div>',
        unsafe_allow_html=True,
    )


def sidebar_nav(role: str, roles_cfg: dict) -> None:
    """Pages grouped by task. A page this role cannot open stays visible, locked, with who can open it."""
    nav_link(page("Home").path, page("Home").label, page("Home").icon)
    for section in SECTIONS:
        st.markdown(f'<div class="cc-navhead">{html.escape(section)}</div>', unsafe_allow_html=True)
        for p in PAGES:
            if p.section != section:
                continue
            if allowed(p.key, role, roles_cfg):
                nav_link(p.path, p.label, p.icon)
            else:
                who = ", ".join(roles_with_access(p.key, roles_cfg)) or "no role"
                nav_link(p.path, p.label, ":material/lock:", disabled=True, help=f"For: {who}")


def section_heading(title: str, sub: str | None = None) -> None:
    st.markdown(f'<div class="cc-section">{html.escape(title)}</div>', unsafe_allow_html=True)
    if sub:
        st.markdown(f'<p class="cc-section-sub">{html.escape(sub)}</p>', unsafe_allow_html=True)


def page_header(key: str, who: str | None = None, *, purpose: str | None = None,
                how_to: list[str] | tuple[str, ...] | None = None, chips: list[str] | None = None) -> None:
    """Section label, title, one-line purpose and who is signed in; optionally a short 'how to use this page'."""
    p = page(key)
    eyebrow = p.section or p.label
    right = f'<span class="cc-chip">{html.escape(who)}</span>' if who else ""
    extra = "".join(f'<span class="cc-chip cc-chip-plain">{html.escape(c)}</span>' for c in (chips or []))
    st.markdown(
        f'<div class="cc-eyebrow">{html.escape(eyebrow)}</div>'
        f'<div class="cc-head-row"><div class="cc-title">{html.escape(p.label if key != "Home" else APP_NAME)}</div>'
        f'<div>{right}{extra}</div></div>'
        f'<p class="cc-purpose">{html.escape(purpose or p.purpose)}</p>',
        unsafe_allow_html=True,
    )
    if how_to:
        with st.expander("How to use this page"):
            st.markdown("\n".join(f"{i}. {step}" for i, step in enumerate(how_to, 1)))


def chips(items: list[str], plain: bool = False) -> None:
    cls = "cc-chip cc-chip-plain" if plain else "cc-chip"
    st.markdown("".join(f'<span class="{cls}">{html.escape(i)}</span>' for i in items), unsafe_allow_html=True)


def feature_card(p: AppPage, *, is_allowed: bool, stat: str | None, who_can: list[str]) -> None:
    """One card on the Overview: what the page is for, what you can do there, a live figure and the way in."""
    with st.container(border=True):
        st.markdown(f"{p.icon} **{p.label}**")
        bullets = "".join(f"<li>{html.escape(c)}</li>" for c in p.can_do)
        st.markdown(
            f'<p class="cc-card-purpose">{html.escape(p.purpose)}</p><ul class="cc-card-list">{bullets}</ul>'
            + (f'<div class="cc-stat">{html.escape(stat)}</div>' if stat else ""),
            unsafe_allow_html=True,
        )
        if is_allowed:
            nav_link(p.path, p.cta or f"Open {p.label}", ":material/arrow_forward:")
        else:
            st.markdown(
                f'<div class="cc-locked">Locked for this role. Open to: {html.escape(", ".join(who_can) or "no role")}.</div>',
                unsafe_allow_html=True,
            )


def open_case_in_queue(case_id: str, label: str = "Decide this case in the case queue", key: str | None = None) -> None:
    """A button that opens the case queue with this case already found (its "Find a case" box)."""
    if st.button(label, key=key or f"open_case_{case_id}"):
        st.session_state["cq_open"] = case_id
        try:
            st.switch_page(page("CaseQueue").path)
        except StreamlitAPIException:
            st.caption(f"Open the case queue and find {case_id}.")


def footer(text: str) -> None:
    st.markdown(f'<div class="cc-footer">{html.escape(text)}</div>', unsafe_allow_html=True)
