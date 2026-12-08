"""
Admin panel — user management (admin only).
"""
import streamlit as st
import sys, os
import html as _html
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import db, auth
import ui
import fresh
import account_links, staff_names
fresh.latest("account_links")

st.set_page_config(page_title="Admin · Cleaning Schedule", page_icon="GC8", layout="wide")

st.markdown("""<style>
[data-testid="stSidebarNav"]{display:none !important;}
</style>""", unsafe_allow_html=True)

# Guard: init defaults
# One guard for every page: it restores a signed-in browser from its cookie
# and, failing that, goes to the sign-in screen. The hand-rolled version that
# used to sit here seeded logged_in=False into the session before init_auth
# ran, which made the restore skip itself -- so a refresh on this page could
# never have brought anybody back, cookie or no cookie.
auth.require_login()
if not auth.can("can_manage_users"):
    st.error("Admin access required.")
    # (navigation via sidebar)
    st.stop()

# ── Theme (shared with main app via session_state) ─────────────────────────────
_THEME = "light"   # locked to formal office theme

# ── CSS ────────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;500;600;700;800&family=DM+Mono:wght@300;400;500&family=DM+Sans:wght@300;400;500;600&display=swap');
:root{
  --bg:#080810; --bg2:#13131f; --border:rgba(99,102,241,.18); --border-hi:rgba(99,102,241,.45);
  --indigo:#6366f1; --cyan:#22d3ee; --rose:#f43f5e;
  --txt:#e2e8f0; --txt2:#94a3b8; --txt3:#475569;
  --radius:14px; --radius-sm:8px;
}
*{box-sizing:border-box;}
html,body,[class*="css"]{font-family:'DM Sans',sans-serif!important;color:var(--txt)!important;}
.stApp{
  background:var(--bg)!important;
  background-image:
    radial-gradient(ellipse 80% 50% at 20% -10%,rgba(124,58,237,.14) 0%,transparent 60%),
    radial-gradient(ellipse 60% 40% at 80% 100%,rgba(34,211,238,.06) 0%,transparent 55%)!important;
}
.block-container{padding-top:1.4rem!important;max-width:1100px;background:transparent!important;}
::-webkit-scrollbar{width:4px;height:4px;}
::-webkit-scrollbar-thumb{background:var(--indigo);border-radius:99px;}

.pg-title{font-family:'Syne',sans-serif!important;font-size:1.6rem;font-weight:800;letter-spacing:-.04em;
  background:linear-gradient(135deg,#fff 0%,#a78bfa 50%,var(--cyan) 100%);
  -webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;margin:0 0 4px}
.pg-sub{font-size:.82rem;color:var(--txt2);margin:0 0 1rem}
.sec{font-family:'DM Mono',monospace!important;font-size:.6rem;font-weight:500;text-transform:uppercase;
     letter-spacing:.16em;color:var(--indigo);padding-bottom:6px;border-bottom:1px solid var(--border);margin:1.2rem 0 .6rem}

.stTabs [data-baseweb="tab-list"]{gap:4px;background:rgba(255,255,255,.03)!important;border:1px solid var(--border)!important;border-radius:var(--radius-sm);padding:4px!important}
.stTabs [data-baseweb="tab"]{border-radius:6px!important;padding:7px 16px!important;font-size:.78rem!important;
  font-weight:600!important;color:var(--txt2)!important;border:none!important;background:transparent!important}
.stTabs [aria-selected="true"]{background:rgba(99,102,241,.2)!important;color:var(--cyan)!important;box-shadow:0 0 0 1px rgba(99,102,241,.4)!important}

section[data-testid="stSidebar"]{
  background:rgba(13,13,26,.88)!important;backdrop-filter:blur(20px)!important;
  border-right:1px solid var(--border)!important;
}
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] *{color:var(--txt2)!important;}
.stButton>button{border-radius:var(--radius-sm)!important;font-weight:600!important;border:1px solid var(--border)!important;
  background:rgba(255,255,255,.04)!important;color:var(--txt)!important;}
.stButton>button:hover{border-color:var(--border-hi)!important;background:rgba(99,102,241,.1)!important;}
.stButton>button[kind="primary"]{background:linear-gradient(135deg,var(--indigo),#818cf8)!important;border:none!important;color:#fff!important;}
.stSelectbox [data-baseweb="select"]>div,.stMultiSelect [data-baseweb="select"]>div,
.stTextInput input,.stTextArea textarea{background:rgba(255,255,255,.03)!important;border:1px solid var(--border)!important;color:var(--txt)!important;}
[data-baseweb="popover"] [role="listbox"],[data-baseweb="menu"]{background:var(--bg2)!important;border:1px solid var(--border)!important;}
label{color:var(--txt2)!important;}
hr{border:none!important;height:1px!important;background:var(--border)!important;}
footer{visibility:hidden!important;}#MainMenu{visibility:hidden!important;}
header[data-testid="stHeader"]{background:transparent!important;height:0!important;}
[data-testid="stSidebarNav"]{display:none !important;}

/* MOBILE */
@media (max-width: 768px) {
  .block-container{padding-left:.5rem!important;padding-right:.5rem!important;max-width:100%!important;}
  .pg-title{font-size:1.3rem!important;}
  .stTabs [data-baseweb="tab-list"]{flex-wrap:wrap!important;}
  .stTabs [data-baseweb="tab"]{padding:5px 10px!important;font-size:.7rem!important;}
  section[data-testid="stSidebar"][aria-expanded="true"]{min-width:88vw!important;max-width:92vw!important;}
  section[data-testid="stSidebar"][aria-expanded="false"]{min-width:0!important;max-width:0!important;margin-left:-92vw!important;}
  [data-testid="stHorizontalBlock"]{flex-direction:column!important;}
  [data-testid="stHorizontalBlock"] > [data-testid="column"]{width:100%!important;flex:1 1 100%!important;min-width:100%!important;}
}
</style>
""", unsafe_allow_html=True)

# Light theme override
if _THEME == "light":
    st.markdown("""<style>
:root{--bg:#f4f5f7;--bg2:#ffffff;--border:#e2e5ea;--border-hi:#c3c9d4;
  --indigo:#2563a8;--cyan:#3b7fb8;
  --txt:#1f2733;--txt2:#5b6675;--txt3:#8a93a1;}
.stApp{background:#f4f5f7!important;background-image:none!important;}
.pg-title{color:#16202e!important;-webkit-text-fill-color:#16202e!important;background:none!important;font-weight:700!important;}
.sec{color:#5b6675!important;border-bottom:1px solid var(--border)!important;}
.stTabs [data-baseweb="tab-list"]{background:#ffffff!important;border:1px solid var(--border)!important;}
.stTabs [aria-selected="true"]{background:#2563a8!important;color:#ffffff!important;}
.stButton>button{background:#ffffff!important;color:var(--txt)!important;border:1px solid var(--border-hi)!important;}
.stButton>button:hover{background:#2563a8!important;color:#ffffff!important;border-color:#2563a8!important;}
section[data-testid="stSidebar"]{background:#ffffff!important;border-right:1px solid var(--border)!important;}
.stSelectbox [data-baseweb="select"]>div,.stTextInput input,.stTextArea textarea{background:#ffffff!important;color:var(--txt)!important;border:1px solid var(--border-hi)!important;}
[data-baseweb="popover"] [role="listbox"],[data-baseweb="menu"]{background:#ffffff!important;}
::-webkit-scrollbar-thumb{background:#c3c9d4!important;}
</style>""", unsafe_allow_html=True)
elif _THEME == "glass-light":
    st.markdown("""<style>
:root{--bg:#eef1f7;--bg2:rgba(255,255,255,.62);--border:rgba(255,255,255,.75);--border-hi:rgba(94,92,230,.45);
  --indigo:#5e5ce6;--cyan:#0a84c1;--txt:#1c1c1e;--txt2:#5b5b60;--txt3:#9a9aa2;}
.stApp{background:#eef1f7!important;background-image:
  radial-gradient(ellipse 90% 60% at 15% -10%,rgba(94,92,230,.14) 0%,transparent 60%),
  radial-gradient(ellipse 70% 50% at 90% 0%,rgba(10,132,193,.10) 0%,transparent 55%)!important;
  background-attachment:fixed!important;}
.kpi{background:rgba(255,255,255,.55)!important;backdrop-filter:blur(26px) saturate(180%)!important;
  -webkit-backdrop-filter:blur(26px) saturate(180%)!important;border:1px solid rgba(255,255,255,.78)!important;
  border-radius:18px!important;box-shadow:0 8px 28px rgba(31,38,135,.10), inset 0 1px 0 rgba(255,255,255,.95)!important;}
.kpi .val{color:#1c1c1e!important;text-shadow:none!important;}
.stTabs [data-baseweb="tab-list"]{background:rgba(255,255,255,.5)!important;border:1px solid rgba(255,255,255,.75)!important;
  backdrop-filter:blur(20px) saturate(170%)!important;-webkit-backdrop-filter:blur(20px) saturate(170%)!important;border-radius:14px!important;}
.stTabs [aria-selected="true"]{background:rgba(255,255,255,.92)!important;color:#5e5ce6!important;
  box-shadow:0 2px 10px rgba(31,38,135,.12)!important;border-radius:10px!important;}
.stButton>button{background:rgba(255,255,255,.6)!important;color:var(--txt)!important;border:1px solid rgba(255,255,255,.8)!important;
  border-radius:13px!important;backdrop-filter:blur(16px)!important;-webkit-backdrop-filter:blur(16px)!important;}
section[data-testid="stSidebar"]{background:rgba(255,255,255,.55)!important;backdrop-filter:blur(34px) saturate(180%)!important;
  -webkit-backdrop-filter:blur(34px) saturate(180%)!important;border-right:1px solid rgba(255,255,255,.7)!important;}
section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] *{color:var(--txt)!important;}
.stSelectbox [data-baseweb="select"]>div,.stDateInput input,.stTextInput input,.stTextArea textarea{
  background:rgba(255,255,255,.62)!important;color:var(--txt)!important;border:1px solid rgba(255,255,255,.85)!important;border-radius:13px!important;}
[data-baseweb="popover"] [role="listbox"],[data-baseweb="menu"]{background:rgba(255,255,255,.92)!important;backdrop-filter:blur(28px)!important;border-radius:14px!important;}
</style>""", unsafe_allow_html=True)

elif _THEME == "glass-dark":
    st.markdown("""<style>
:root{--bg:#0b0b0f;--bg2:rgba(38,38,48,.5);--border:rgba(255,255,255,.14);--border-hi:rgba(125,122,255,.5);
  --indigo:#7d7aff;--cyan:#64d2ff;--txt:#f2f2f7;--txt2:#aeaeb6;--txt3:#6c6c75;}
.stApp{background:#0b0b0f!important;background-image:
  radial-gradient(ellipse 90% 60% at 15% -10%,rgba(125,122,255,.16) 0%,transparent 60%),
  radial-gradient(ellipse 70% 50% at 90% 0%,rgba(100,210,255,.09) 0%,transparent 55%)!important;
  background-attachment:fixed!important;}
.kpi{background:rgba(36,36,46,.45)!important;backdrop-filter:blur(26px) saturate(160%)!important;
  -webkit-backdrop-filter:blur(26px) saturate(160%)!important;border:1px solid rgba(255,255,255,.14)!important;
  border-radius:18px!important;box-shadow:0 8px 28px rgba(0,0,0,.45), inset 0 1px 0 rgba(255,255,255,.10)!important;}
.kpi .val{color:#f2f2f7!important;text-shadow:0 0 20px rgba(125,122,255,.4)!important;}
.stTabs [data-baseweb="tab-list"]{background:rgba(36,36,46,.45)!important;border:1px solid rgba(255,255,255,.13)!important;
  backdrop-filter:blur(22px) saturate(150%)!important;-webkit-backdrop-filter:blur(22px) saturate(150%)!important;border-radius:14px!important;}
.stTabs [aria-selected="true"]{background:rgba(125,122,255,.25)!important;color:#cfcdff!important;
  box-shadow:0 0 0 1px rgba(125,122,255,.45)!important;border-radius:10px!important;}
.stButton>button{background:rgba(46,46,58,.5)!important;color:var(--txt)!important;border:1px solid rgba(255,255,255,.15)!important;
  border-radius:13px!important;backdrop-filter:blur(18px)!important;-webkit-backdrop-filter:blur(18px)!important;}
section[data-testid="stSidebar"]{background:rgba(22,22,30,.55)!important;backdrop-filter:blur(36px) saturate(160%)!important;
  -webkit-backdrop-filter:blur(36px) saturate(160%)!important;border-right:1px solid rgba(255,255,255,.12)!important;}
.stSelectbox [data-baseweb="select"]>div,.stDateInput input,.stTextInput input,.stTextArea textarea{
  background:rgba(36,36,46,.5)!important;color:var(--txt)!important;border:1px solid rgba(255,255,255,.15)!important;border-radius:13px!important;}
[data-baseweb="popover"] [role="listbox"],[data-baseweb="menu"]{background:rgba(30,30,40,.92)!important;backdrop-filter:blur(30px)!important;border-radius:14px!important;}
</style>""", unsafe_allow_html=True)

cu = auth.current_user()

# ── Manual sidebar navigation (replaces hidden auto-nav) ─────────────────────
fresh.latest("i18n", "ui")    # the menu as it is on disk, not as first loaded
ui.topnav("Admin")
st.markdown('<p class="pg-title"> Admin Panel</p>', unsafe_allow_html=True)
st.markdown(f'<p class="pg-sub">Logged in as <strong>{cu["username"]}</strong> · User management & system settings</p>',
            unsafe_allow_html=True)

if auth.VIEW_ONLY:
    # View-only mode (Hari, 8 Dec 2026): no Service Passwords tab.
    tab_users, tab_create, tab_pw, tab_activity, tab_light = st.tabs(
        ["All Users", "Create User", "Reset Password", "Activity", "Light Duty"])
    tab_svc = ui.hidden_box("adm_closed_svc")
else:
    tab_users, tab_create, tab_pw, tab_activity, tab_svc, tab_light = st.tabs(
        ["All Users", "Create User", "Reset Password", "Activity", "Service Passwords", "Light Duty"])

# ═══════════════════════════════════════════════════════════════════════════════
# LIGHT DUTY (HP, 4 Nov): who the schedule frees, or gives the least, first
# ═══════════════════════════════════════════════════════════════════════════════
with tab_light:
    st.markdown('<p class="sec">Light duty</p>', unsafe_allow_html=True)
    st.caption("Housekeepers listed here are left free whenever the day has someone to take "
               "their place, and otherwise get the lightest day. Applies from the next "
               "Generate or 5 AM build. Only the names are stored -- never the reason.")
    _ld = (db._load_key("light_duty") or {})
    _ld_now = [str(n) for n in _ld.get("names") or []]
    _hk_names = sorted(set((db._load_key("roster") or {}).get("hk_roster") or {}) | set(_ld_now))
    _ld_pick = st.multiselect("On light duty", _hk_names, default=_ld_now, key="ld_names")
    if st.button("Save light duty", key="ld_save", type="primary"):
        db._upsert_key("light_duty", {"names": _ld_pick, "set_by": cu["username"],
                                      "at": __import__("clock").stamp()})
        st.success("Saved." if _ld_pick else "Saved -- nobody on light duty.")
    if _ld.get("set_by"):
        st.caption(f'Last changed by {_ld["set_by"]} · {str(_ld.get("at", ""))[:16].replace("T", " ")}')

# ═══════════════════════════════════════════════════════════════════════════════
# ALL USERS
# ═══════════════════════════════════════════════════════════════════════════════
with tab_users:
    st.markdown('<p class="sec">User Roster</p>', unsafe_allow_html=True)

    users = db.load_users()
    if not users:
        st.info("No users found.")
    else:
        # Theme-aware colors for the iframe table
        if _THEME.endswith("light"):
            _t_txt="#0f172a"; _t_txt2="#64748b"; _t_th_bg="#f8fafc"; _t_th_tx="#64748b"
            _t_card_bg="#ffffff"; _t_card_br="#e2e8f0"; _t_row_br="#f1f5f9"
            _t_sh="0 2px 12px rgba(0,0,0,.05)"
        else:
            _t_txt="#e2e8f0"; _t_txt2="#94a3b8"; _t_th_bg="rgba(99,102,241,.06)"; _t_th_tx="#475569"
            _t_card_bg="rgba(13,13,26,.9)"; _t_card_br="rgba(99,102,241,.18)"; _t_row_br="rgba(99,102,241,.08)"
            _t_sh="0 8px 32px rgba(0,0,0,.35)"
        ROLE_COL = {"admin":"#a78bfa","rqs":"#5eead4","housekeeper":"#93c5fd","houseperson":"#fcd34d"} if not _THEME.endswith("light") else {"admin":"#7C3AED","rqs":"#0D9488","housekeeper":"#2563EB","houseperson":"#B45309"}
        ROLE_BG  = {"admin":"rgba(167,139,250,.15)","rqs":"rgba(20,184,166,.15)","housekeeper":"rgba(37,99,235,.15)","houseperson":"rgba(245,158,11,.15)"} if not _THEME.endswith("light") else {"admin":"#F5F3FF","rqs":"#ECFDF5","housekeeper":"#EFF6FF","houseperson":"#FFFBEB"}
        rows_html = ""
        for u in users:
            role = u.get("role","")
            ac   = ROLE_COL.get(role,"#94a3b8")
            bg   = ROLE_BG.get(role,"rgba(148,163,184,.15)")
            badge= (f'<span style="background:{bg};color:{ac};border-radius:6px;'
                    f'padding:2px 10px;font-size:.71rem;font-weight:700">{role.title()}</span>')
            ll   = u.get("last_login","—") or "Never"
            if ll != "—"and ll != "Never":
                ll = ll[:16].replace("T"," ")
            rows_html += f"""<tr>
              <td style="padding:10px 14px;font-weight:600;color:{_t_txt};border-bottom:1px solid {_t_row_br}">{_html.escape(u.get("username",""))}</td>
              <td style="padding:10px 14px;border-bottom:1px solid {_t_row_br}">{badge}</td>
              <td style="padding:10px 14px;color:{_t_txt2};font-size:.78rem;border-bottom:1px solid {_t_row_br}">{_html.escape(str(u.get("created_at",""))[:10])}</td>
              <td style="padding:10px 14px;color:{_t_txt2};font-size:.78rem;border-bottom:1px solid {_t_row_br}">{_html.escape(ll)}</td>
            </tr>"""
        th_s = (f"padding:9px 14px;text-align:left;font-size:.6rem;font-weight:500;font-family:'DM Mono',monospace;"
                f"text-transform:uppercase;letter-spacing:.1em;color:{_t_th_tx};"
                f"background:{_t_th_bg};border-bottom:1px solid {_t_card_br}")
        tbl = f"""<!DOCTYPE html><html><head>
<style>@import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=DM+Sans:wght@400;500;600&display=swap');
*{{box-sizing:border-box;margin:0;padding:0;font-family:'DM Sans',sans-serif;}}</style>
</head><body>
<div style="border-radius:14px;overflow:hidden;border:1px solid {_t_card_br};background:{_t_card_bg};box-shadow:{_t_sh}">
<table style="width:100%;border-collapse:collapse;font-size:.82rem">
  <thead><tr>
    <th style="{th_s}">Username</th><th style="{th_s}">Role</th>
    <th style="{th_s}">Created</th><th style="{th_s}">Last Login</th>
  </tr></thead><tbody>{rows_html}</tbody>
</table></div></body></html>"""
        import streamlit.components.v1 as components
        components.html(tbl, height=max(80+len(users)*46,120), scrolling=False)

    # Edit role + delete
    st.markdown('<p class="sec"style="margin-top:1.2rem">Edit User</p>', unsafe_allow_html=True)
    usernames = [u["username"] for u in users if u["username"] != cu["username"]]
    if usernames:
        col_u, col_r = st.columns([2,2])
        with col_u:
            edit_user = st.selectbox("User", usernames, key="edit_user_sel")
        with col_r:
            current_role = next((u["role"] for u in users if u["username"]==edit_user), "housekeeper")
            new_role = st.selectbox("New Role", db.ROLES,
                                    index=db.ROLES.index(current_role) if current_role in db.ROLES else 0,
                                    key="edit_role_sel")

        btn_col1, btn_col2, _ = st.columns([1,1,3])
        with btn_col1:
            save_clicked = st.button("Save Role", key="btn_save_role", use_container_width=True)
        with btn_col2:
            del_clicked = st.button("Delete User", key="btn_del_user", use_container_width=True)

        if save_clicked:
            ok, msg = db.update_role(edit_user, new_role)
            if ok:
                st.success(msg)
            else:
                st.error(msg)

        if del_clicked:
            ok, msg = db.delete_user(edit_user)
            if ok:
                try:
                    account_links.set_link(edit_user, "", cu["username"])
                except Exception:
                    pass
                st.success(msg)
            else:
                st.error(msg)

        # Which row of the staff sheet this account is (account_links).
        try:
            _lk_people = list(account_links.sheet_people())
            _lk_now = account_links.link_for(edit_user)
        except Exception as _ex:
            st.warning(f"Could not read the staff sheet: {_ex}")
            _lk_people, _lk_now = [], ""
        _lk_opts = [""] + sorted(set(_lk_people) | ({_lk_now} if _lk_now else set()), key=str.lower)
        col_l, col_lb = st.columns([3, 1])
        with col_l:
            _lk_new = st.selectbox(
                "Name on the staff schedule", _lk_opts, index=_lk_opts.index(_lk_now),
                key=f"edit_link_sel_{edit_user}",
                format_func=lambda n: n or "— not linked (guessed from the name) —")
        with col_lb:
            st.markdown('<div style="height:1.75rem"></div>', unsafe_allow_html=True)
            if st.button("Save Link", key="btn_save_link", use_container_width=True):
                try:
                    account_links.set_link(edit_user, _lk_new, cu["username"])
                    st.success(f"{edit_user} → {_lk_new}" if _lk_new else f"{edit_user}: link removed.")
                except Exception as _ex:
                    st.error(str(_ex))
    else:
        st.info("No other users to edit.")

def _welcome_box(key, btn):
    """The login details to send someone, ready to copy (the box's copy
    button, top right). Kept in this session only, until Done."""
    w = st.session_state.get(key)
    if not w:
        return
    with st.container(border=True):
        st.markdown(f"**Message for {_html.escape(w['for'])}** — copy it with the button "
                    "at the top right of the box and send it to them.")
        st.code(w["text"], language=None, wrap_lines=True)
        if st.button("Done — clear this message", key=btn):
            st.session_state.pop(key, None)
            st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
# CREATE USER
# ═══════════════════════════════════════════════════════════════════════════════
with tab_create:
    st.markdown('<p class="sec">Create New User</p>', unsafe_allow_html=True)
    # Who on the sheet has no account yet -- a new hire, usually by first name
    # alone -- comes first in the picker, so the account is linked to its row
    # as it is made and My Home / My Rooms never have to guess (11 Nov).
    try:
        _people = account_links.sheet_people()
        _aliases = staff_names.aliases()
        _open = account_links.unaccounted(db._client().table("app_users")
                                          .select("username,display_name").execute().data,
                                          _people, _aliases)
    except Exception as _ex:
        st.warning(f"Could not read the staff sheet: {_ex}")
        _people, _open = {}, []
    _open_names = [n for n, _ in _open]
    _pick = [""] + _open_names + [n for n in _people if n not in _open_names]
    if _open:
        with st.expander(f"On the staff sheet with no account ({len(_open)})", expanded=False):
            st.caption("From last week's sheet onward, nobody linked or matched to them. "
                       "Managers, sales and the ice rink are on the sheet too -- not "
                       "everyone here needs an account.")
            st.markdown("\n".join(f"- **{_html.escape(n)}** · {_html.escape(s)}" for n, s in _open))

    with st.form("create_user_form"):
        c1, c2 = st.columns(2)
        with c1:
            new_uname = st.text_input("Username", help="Their work e-mail, e.g. krafael@grandtimber.com")
            new_disp  = st.text_input("Display name", help="What the app greets them by. "
                                      "Leave empty to use the schedule name.")
            new_role  = st.selectbox("Role", db.ROLES)
        with c2:
            new_pw    = st.text_input("Password", type="password")
            new_pw2   = st.text_input("Confirm Password", type="password")
            new_link  = st.selectbox(
                "Their name on the staff schedule", _pick,
                format_func=lambda n: "— not on the schedule —" if not n else
                (f"{n} · {_people.get(n, '')} · no account yet" if n in _open_names
                 else f"{n} · {_people.get(n, '')}"),
                help="Links the account to their row on the weekly staff sheet, so My Home "
                     "shows their week and My Rooms their rooms.")
        submitted = st.form_submit_button("Create User", type="primary")
        if submitted:
            if new_pw != new_pw2:
                st.error("Passwords don't match.")
            elif len(new_pw) < 6:
                st.error("Password must be at least 6 characters.")
            else:
                ok, msg = db.create_user(new_uname, new_pw, new_role)
                if ok:
                    try:
                        _disp = new_disp.strip() or new_link
                        if _disp:
                            account_links.set_display_name(new_uname, _disp)
                        if new_link:
                            account_links.set_link(new_uname, new_link, cu["username"])
                            msg += f" Linked to “{new_link}” on the schedule."
                    except Exception as _ex:
                        st.warning(f"Account made, but the link was not saved: {_ex}")
                    # The message to send them, shown below until dismissed.
                    st.session_state["_welcome"] = {
                        "for": new_uname, "text": account_links.welcome_text(
                            new_uname, new_pw, new_disp.strip() or new_link, new_role)}
                st.success(msg) if ok else st.error(msg)

    _welcome_box("_welcome", "welcome_done")

    st.markdown("""
<div style="background:#fef3c7;border:1px solid #fcd34d;border-radius:10px;
            padding:12px 16px;font-size:.8rem;color:#92400e;margin-top:12px">
  <strong>Role permissions:</strong><br>
   <strong>Admin</strong> — Full access: generate schedules, manage users, edit everything<br>
   <strong>RQS</strong> — Paste room data, generate schedules, view all tabs and dashboard<br>
   <strong>Housekeeper</strong> — View-only: see their groups and the schedule
</div>
""", unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# RESET PASSWORD
# ═══════════════════════════════════════════════════════════════════════════════
with tab_pw:
    st.markdown('<p class="sec">Reset User Password</p>', unsafe_allow_html=True)
    all_users = db.load_users()
    unames_all = [u["username"] for u in all_users]
    if unames_all:
        with st.form("reset_pw_form"):
            target_user = st.selectbox("User to reset", unames_all)
            new_pw_r    = st.text_input("New Password", type="password")
            new_pw_r2   = st.text_input("Confirm New Password", type="password")
            if st.form_submit_button("Reset Password", type="primary"):
                if new_pw_r != new_pw_r2:
                    st.error("Passwords don't match.")
                elif len(new_pw_r) < 6:
                    st.error("Minimum 6 characters.")
                else:
                    ok, msg = db.update_password(target_user, new_pw_r)
                    st.success(msg) if ok else st.error(msg)
                    if ok:
                        _u = next((u for u in all_users if u["username"] == target_user), {})
                        st.session_state["_reset_msg"] = {
                            "for": target_user, "text": account_links.welcome_text(
                                target_user, new_pw_r, _u.get("display_name") or "",
                                _u.get("role") or "", reset=True)}
    _welcome_box("_reset_msg", "reset_msg_done")

    # Change own password
    st.markdown('<p class="sec"style="margin-top:1.2rem">Change My Password</p>', unsafe_allow_html=True)
    with st.form("change_own_pw"):
        old_pw  = st.text_input("Current Password", type="password")
        new_pw_own = st.text_input("New Password", type="password")
        new_pw_own2= st.text_input("Confirm", type="password")
        if st.form_submit_button("Update My Password"):
            verified = db.authenticate(cu["username"], old_pw)
            if not verified:
                st.error("Current password incorrect.")
            elif new_pw_own != new_pw_own2:
                st.error("New passwords don't match.")
            elif len(new_pw_own) < 6:
                st.error("Minimum 6 characters.")
            else:
                ok, msg = db.update_password(cu["username"], new_pw_own)
                st.success(msg) if ok else st.error(msg)
# ═══════════════════════════════════════════════════════════════════════════════
# ACTIVITY — who is using the app
# ═══════════════════════════════════════════════════════════════════════════════
with tab_activity:
    st.markdown('<p class="sec">App Usage</p>', unsafe_allow_html=True)
    st.caption("Who has signed in, how often, and when they were last active.")

    from datetime import datetime, timezone, timedelta
    _MTN = timezone(timedelta(hours=-7))   # Mountain Time (matches the schedule app)
    def _fmt_mtn(ts):
        if not ts: return "—"
        try:
            s = str(ts).replace("Z", "+00:00")
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(_MTN).strftime("%b %d, %Y · %I:%M %p")
        except Exception:
            return str(ts)
    def _ago(ts):
        try:
            s = str(ts).replace("Z", "+00:00")
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
            delta = datetime.now(timezone.utc) - dt
            secs = int(delta.total_seconds())
            if secs < 60:    return "just now"
            if secs < 3600:  return f"{secs//60}m ago"
            if secs < 86400: return f"{secs//3600}h ago"
            return f"{secs//86400}d ago"
        except Exception:
            return ""

    summary = db.login_summary()
    events  = db.load_login_events(100)

    if not summary:
        st.info("No sign-ins recorded yet. Activity will appear here as people log in.")
    else:
        # Top-line metrics
        c1, c2, c3 = st.columns(3)
        c1.metric("People signed in", len(summary))
        c2.metric("Total sign-ins", sum(r["count"] for r in summary))
        _last = summary[0]["last_ts"] if summary else ""
        c3.metric("Most recent", _ago(_last) or "—")

        ROLE_LBL = {"admin":"Admin","rqs":"RQS","housekeeper":"Housekeeper","houseperson":"Houseperson"}

        # Per-user rollup
        st.markdown('<p class="sec"style="margin-top:1.2rem">By Person</p>', unsafe_allow_html=True)
        for r in summary:
            role_lbl = ROLE_LBL.get(r["role"], r["role"] or "—")
            st.markdown(
                f'<div style="display:flex;justify-content:space-between;align-items:center;'
                f'background:#ffffff;border:1px solid #e2e5ea;border-radius:10px;'
                f'padding:10px 14px;margin-bottom:6px">'
                f'<div><span style="font-weight:600;color:#16202e">{_html.escape(r["display_name"])}</span>'
                f'<span style="color:#8a93a1;font-size:.78rem;margin-left:8px">{role_lbl}</span></div>'
                f'<div style="text-align:right">'
                f'<div style="color:#16202e;font-size:.82rem">{_fmt_mtn(r["last_ts"])}</div>'
                f'<div style="color:#8a93a1;font-size:.72rem">{r["count"]} sign-in(s) · {_ago(r["last_ts"])}</div>'
                f'</div></div>',
                unsafe_allow_html=True)

        # Recent sign-in feed
        st.markdown('<p class="sec"style="margin-top:1.2rem">Recent Sign-ins</p>', unsafe_allow_html=True)
        feed = ""
        for e in events[:40]:
            nm = _html.escape(e.get("display_name") or e.get("username","?"))
            role_lbl = ROLE_LBL.get(e.get("role",""), e.get("role","") or "")
            feed += (f'<div style="display:flex;justify-content:space-between;'
                     f'padding:6px 2px;border-bottom:1px solid #eef0f3;font-size:.8rem">'
                     f'<span style="color:#1f2733">{nm}'
                     f'<span style="color:#8a93a1;font-size:.72rem;margin-left:6px">{role_lbl}</span></span>'
                     f'<span style="color:#5b6675">{_fmt_mtn(e.get("ts",""))}</span></div>')
        st.markdown(f'<div style="background:#ffffff;border:1px solid #e2e5ea;'
                    f'border-radius:10px;padding:8px 14px">{feed}</div>', unsafe_allow_html=True)

# ═══════════════════════════════════════════════════════════════════════════════
# SERVICE PASSWORDS — the logins the agent PCs use (credentials.py)
# ═══════════════════════════════════════════════════════════════════════════════
with tab_svc:
    import credentials as _cr
    import clock as _clock
    from datetime import datetime as _dtm

    def _when(ts):
        try:
            return _dtm.fromisoformat(str(ts)).astimezone(_clock.MTN).strftime("%b %d · %I:%M %p")
        except Exception:
            return "—"

    def _pill(ok, text):
        col, bg = ("#0f766e", "#ecfdf5") if ok else ("#b42318", "#fef3f2")
        return (f'<span style="background:{bg};color:{col};border-radius:999px;'
                f'padding:2px 10px;font-size:.74rem;font-weight:600">{_html.escape(text)}</span>')

    st.markdown('<p class="sec">Service Passwords</p>', unsafe_allow_html=True)
    st.caption("When a service password changes, set it here. Each PC that runs the agent "
               "tries the new password first and keeps it only if the service accepts it. "
               "The password is encrypted for each PC; nobody can read it back, here or in "
               "the database.")

    try:
        _agents, _stat, _pend = _cr.agents(), _cr.statuses(), _cr.pending()
    except Exception as _ex:
        st.error(f"Couldn't load the agent PCs: {_ex}")
        _agents, _stat, _pend = [], {}, {}

    if not _agents:
        st.info("No agent PC has registered yet. A PC registers itself the first time "
                "its agent starts with this version (office PC: run_agent.bat; backup PC: "
                "run_backup_agent.bat).")

    _ROLE = {"office": "Office PC", "backup": "Backup PC"}
    for _svc, _meta in _cr.SERVICES.items():
        with st.container(border=True):
            st.markdown(f"**{_meta['label']}** · <span style='color:#8a93a1;font-size:.8rem'>"
                        f"{_html.escape(_meta['used_for'])}</span>", unsafe_allow_html=True)
            # One line per PC: what it last reported, and anything still waiting.
            for _a in _agents:
                _h = _a["host"]
                _s, _p = _stat.get((_h, _svc)), _pend.get((_h, _svc))
                _bits = [f"<b>{_html.escape(_ROLE.get(_a.get('role'), _a.get('role') or 'PC'))}</b> "
                         f"<span style='color:#8a93a1'>{_html.escape(_h)}</span>"]
                if _p:
                    _bits.append(_pill(True, f"waiting for this PC · {_p.get('action')} "
                                             f"asked {_when(_p.get('at'))}"))
                if _s and _s.get("waiting"):
                    # A hand-over waiting on a phone approval: the number, big.
                    _bits.append(f"<span style='background:#fff7e6;color:#8a4b00;border-radius:8px;"
                                 f"padding:4px 12px;font-weight:700'>⏳ {_html.escape(str(_s.get('msg')))}"
                                 f" ({_html.escape(str(_s.get('username') or ''))})</span>")
                elif _s:
                    _who = f" as {_s['username']}" if _s.get("username") else ""
                    _bits.append(_pill(bool(_s.get("ok")), f"{_s.get('action')}{_who}: {_s.get('msg')}"))
                    _bits.append(f"<span style='color:#8a93a1;font-size:.74rem'>{_when(_s.get('at'))}"
                                 f" · by {_html.escape(str(_s.get('by') or '—'))}</span>")
                elif not _p:
                    _bits.append("<span style='color:#8a93a1;font-size:.74rem'>nothing reported yet</span>")
                st.markdown(" &nbsp; ".join(_bits), unsafe_allow_html=True)
                _c1, _c2, _ = st.columns([1, 1, 3])
                if _c1.button("Test", key=f"svc_test_{_svc}_{_h}", use_container_width=True):
                    _cr.request_action(_h, _svc, "test", cu["username"])
                    st.toast(f"Asked {_h} to test its {_meta['label']} sign-in.")
                    st.rerun()
                if _meta["kind"] in ("signin", "account") and _c2.button(
                        "Open sign-in", key=f"svc_signin_{_svc}_{_h}", use_container_width=True,
                        help="Opens the Microsoft 365 sign-in window on that PC; someone "
                             "there signs in, closes the window, then you press Test."):
                    _cr.request_action(_h, _svc, "signin", cu["username"])
                    st.toast(f"Asked {_h} to open the sign-in window.")
                    st.rerun()

            if _meta["kind"] in ("password", "account") and _agents:
                _acct = _meta["kind"] == "account"
                if _acct:
                    st.caption("**Hand over** to another Microsoft 365 account -- a manager's, if the "
                               "one in use is switched off. Each PC signs in with it in a new browser "
                               "profile and shows the phone-approval number above while it waits; "
                               "it switches only once it can read GC8 Inspections, the front desk's "
                               "Daily Tasks and Outlook. Until then the current sign-in stays in use.")
                with st.form(f"svc_pw_{_svc}", clear_on_submit=True):
                    _known = next((s.get("username") for (h, sv), s in _stat.items()
                                   if sv == _svc and s.get("username") and s.get("ok")), "")
                    _u = st.text_input("Microsoft 365 e-mail" if _acct else f"{_meta['label']} username",
                                       value=_known)
                    _p1 = st.text_input("New password", type="password")
                    _p2 = st.text_input("Confirm new password", type="password")
                    if st.form_submit_button("Hand over on all agent PCs" if _acct
                                             else "Update on all agent PCs", type="primary"):
                        if not _u.strip() or not _p1:
                            st.error("Username and password are both needed.")
                        elif _p1 != _p2:
                            st.error("Passwords don't match.")
                        else:
                            _sent = _cr.request_password(_svc, _u.strip(), _p1, cu["username"])
                            st.success(f"Sent to {', '.join(_sent)}. Each PC signs in with it "
                                       "within five minutes; refresh to see the result.")
            if _meta["kind"] == "signin":
                st.caption("Microsoft 365 isn't a stored password: SharePoint is read through a "
                           "browser sign-in on each PC (usually with a phone approval). After a "
                           "password change, press Open sign-in for that PC and have someone "
                           "there sign in.")

    # ── Teams chats: the workflow addresses the morning notes go to ─────────
    # Hari, 25 Nov: if the account that made the workflows goes, a new one
    # makes them again from the template and pastes the addresses here.
    st.markdown('<p class="sec" style="margin-top:1.2rem">Teams chats</p>', unsafe_allow_html=True)
    st.caption("Where the morning notes and alerts are posted. Each chat has a Teams workflow "
               "that belongs to the account that made it. If that account changes, make the "
               "workflow again under the new one (steps below) and paste its address here. "
               "Addresses are shown cut short: anyone with one can post to that chat.")
    try:
        import teams_notes
        fresh.latest("teams_notes")
        import teams_notes as _tn
        _hooks = db._load_key(_tn.WEBHOOKS_KEY) or {}
        _sent = db._load_key(_tn.SENT_KEY) or {}
    except Exception as _ex:
        st.error(f"Couldn't read the Teams settings: {_ex}")
        _tn, _hooks, _sent = None, {}, {}
    if _tn:
        for _chat, (_cname, _what) in _tn.CHATS.items():
            with st.container(border=True):
                _last = (_sent.get("results") or {}).get(_chat)
                _ok = str(_last) in ("200", "202")
                _flow = (_hooks.get("flows") or {}).get(_chat, "")
                _by = (_hooks.get("by_chat") or {}).get(_chat) or _hooks.get("set_by") or "—"
                _at = (_hooks.get("at_chat") or {}).get(_chat) or _hooks.get("set_at")
                st.markdown(
                    f"**{_html.escape(_cname)}** · <span style='color:#8a93a1;font-size:.8rem'>"
                    f"{_html.escape(_what)}</span><br>"
                    f"<span style='font-size:.8rem;color:#5b6675'>Workflow: {_html.escape(_flow or '—')} · "
                    f"address <code>{_html.escape(_tn.mask(_hooks.get(_chat)))}</code> · set by "
                    f"{_html.escape(str(_by))} {_when(_at) if _at else ''}</span><br>"
                    + (_pill(_ok, f"last morning send ({_sent.get('date')}): "
                                  f"{'delivered' if _ok else _last}") if _last else
                       "<span style='color:#8a93a1;font-size:.78rem'>no morning send recorded</span>"),
                    unsafe_allow_html=True)
                with st.form(f"tw_{_chat}", clear_on_submit=True):
                    _new = st.text_input("New workflow address", key=f"tw_url_{_chat}",
                                         placeholder="https://…powerplatform.com…/invoke?…")
                    _fname = st.text_input("Workflow name (optional)", value=_flow, key=f"tw_name_{_chat}")
                    _try = st.checkbox("Send a test card to this chat now", value=(_chat == "test"),
                                       key=f"tw_try_{_chat}")
                    if st.form_submit_button("Save address"):
                        try:
                            _tn.set_webhook(_chat, _new, cu["username"], _fname.strip())
                            st.success("Saved. The morning notes go to the new address from now on.")
                            if _try:
                                _code, _body = _tn.send_test(_chat, cu.get("display_name") or cu["username"])
                                (st.success if _code in (200, 202) else st.error)(
                                    f"Test card: {'delivered' if _code in (200, 202) else f'HTTP {_code} {_body[:120]}'}")
                        except Exception as _ex:
                            st.error(f"Not saved: {_ex}")
                _c1, _c2, _ = st.columns([1, 1, 3])
                if _c1.button("Send test card", key=f"tw_test_{_chat}", use_container_width=True):
                    _code, _body = _tn.send_test(_chat, cu.get("display_name") or cu["username"])
                    (st.success if _code in (200, 202) else st.error)(
                        "Delivered." if _code in (200, 202) else f"Not delivered: HTTP {_code} {_body[:120]}")
                if (_hooks.get("history") or {}).get(_chat) and _c2.button(
                        "Undo last change", key=f"tw_undo_{_chat}", use_container_width=True,
                        help="Put back the address this chat had before the last save."):
                    _tn.undo_webhook(_chat, cu["username"])
                    st.rerun()
        with st.expander("Make a chat's workflow again under a new account (about 2 minutes)"):
            st.markdown("\n".join(f"{i}. {s}" for i, s in enumerate(_tn.RECREATE, 1)))
            st.caption("The cards themselves are built by the app, so nothing else in the workflow "
                       "needs setting up. Do it once for each chat above.")

    with st.expander("Not set here"):
        for _name, _where in _cr.NOT_HERE:
            st.markdown(f"**{_name}** — {_html.escape(_where)}")
        if _agents:
            _gone = st.selectbox("Forget a PC that no longer runs the agent",
                                 ["—"] + [a["host"] for a in _agents], key="svc_forget_sel")
            if _gone != "—" and st.button(f"Forget {_gone}", key="svc_forget_btn"):
                _cr.forget_agent(_gone)
                st.rerun()
