import streamlit as st
import sqlite3
import pandas as pd
import csv
import io
from datetime import datetime, date, timedelta
import hashlib

# ─── PAGE CONFIG ────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Break Tracker",
    page_icon="☕",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── CUSTOM CSS ─────────────────────────────────────────────────────────────
st.markdown("""
<style>
    /* Main background */
    .stApp { background-color: #f0f2f6; }

    /* Card style for break buttons */
    .break-card {
        background: white;
        border-radius: 12px;
        padding: 20px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.08);
        margin-bottom: 16px;
    }

    /* Metric cards */
    div[data-testid="metric-container"] {
        background: white;
        border-radius: 10px;
        padding: 12px 18px;
        box-shadow: 0 2px 6px rgba(0,0,0,0.07);
    }

    /* Active break banner */
    .active-break-banner {
        background: linear-gradient(135deg, #ff6b6b, #ee5a24);
        color: white;
        border-radius: 10px;
        padding: 16px 20px;
        font-size: 17px;
        font-weight: 600;
        margin-bottom: 20px;
        text-align: center;
        animation: pulse 2s infinite;
    }

    @keyframes pulse {
        0%   { box-shadow: 0 0 0 0 rgba(238,90,36,0.4); }
        70%  { box-shadow: 0 0 0 10px rgba(238,90,36,0); }
        100% { box-shadow: 0 0 0 0 rgba(238,90,36,0); }
    }

    /* Section headers */
    .section-header {
        font-size: 20px;
        font-weight: 700;
        color: #2d3436;
        margin-bottom: 12px;
        border-left: 4px solid #6c5ce7;
        padding-left: 10px;
    }

    /* Table styling */
    .dataframe { font-size: 13px !important; }

    /* Hide streamlit branding */
    #MainMenu, footer { visibility: hidden; }

    /* Sidebar */
    section[data-testid="stSidebar"] { background: #2d3436; }
    section[data-testid="stSidebar"] * { color: #dfe6e9 !important; }
    section[data-testid="stSidebar"] .stSelectbox label,
    section[data-testid="stSidebar"] .stTextInput label { color: #b2bec3 !important; }
</style>
""", unsafe_allow_html=True)

# ─── DATABASE SETUP ──────────────────────────────────────────────────────────
@st.cache_resource
def get_connection():
    conn = sqlite3.connect("breaks_production.db", check_same_thread=False)
    c = conn.cursor()

    # Users table
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            name     TEXT    NOT NULL,
            role     TEXT    NOT NULL DEFAULT 'employee',
            password TEXT    NOT NULL,
            created  TEXT    NOT NULL
        )
    """)

    # Breaks table
    c.execute("""
        CREATE TABLE IF NOT EXISTS breaks (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id  INTEGER NOT NULL,
            username TEXT    NOT NULL,
            type     TEXT    NOT NULL,
            start    TEXT    NOT NULL,
            end      TEXT,
            duration REAL,
            date     TEXT    NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # Seed default admin if not exists
    c.execute("SELECT COUNT(*) FROM users WHERE role='admin'")
    if c.fetchone()[0] == 0:
        pwd = hashlib.sha256("admin123".encode()).hexdigest()
        c.execute(
            "INSERT INTO users (name, role, password, created) VALUES (?, ?, ?, ?)",
            ("Admin", "admin", pwd, datetime.now().isoformat())
        )

    conn.commit()
    return conn

conn = get_connection()
c    = conn.cursor()

# ─── BREAK TYPES ────────────────────────────────────────────────────────────
BREAK_TYPES = {
    "🚽 Loo Break":        "Loo Break",
    "☕ Short Break":      "Short Break",
    "🍽️ Meal Break":      "Meal Break",
    "📋 Meeting":          "Meeting",
    "🚬 Smoke Break":      "Smoke Break",
    "🧘 Wellness/Prayer":  "Wellness/Prayer",
    "💻 Technical Issue":  "Technical Issue",
    "📞 Personal Call":    "Personal Call",
}

# ─── HELPERS ────────────────────────────────────────────────────────────────
def hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()

def register_user(name: str, role: str, password: str) -> bool:
    try:
        c.execute(
            "INSERT INTO users (name, role, password, created) VALUES (?, ?, ?, ?)",
            (name, role, hash_pw(password), datetime.now().isoformat())
        )
        conn.commit()
        return True
    except Exception:
        return False

def authenticate(name: str, password: str):
    c.execute(
        "SELECT id, name, role FROM users WHERE name=? AND password=?",
        (name, hash_pw(password))
    )
    return c.fetchone()

def get_active_break(user_id: int):
    c.execute(
        "SELECT id, type, start FROM breaks WHERE user_id=? AND end IS NULL ORDER BY id DESC LIMIT 1",
        (user_id,)
    )
    return c.fetchone()

def start_break(user_id: int, username: str, btype: str):
    now = datetime.now()
    c.execute(
        "INSERT INTO breaks (user_id, username, type, start, date) VALUES (?, ?, ?, ?, ?)",
        (user_id, username, btype, now.isoformat(), now.date().isoformat())
    )
    conn.commit()

def end_break(break_id: int, start_iso: str) -> float:
    now   = datetime.now()
    start = datetime.fromisoformat(start_iso)
    dur   = round((now - start).total_seconds() / 60, 2)
    c.execute(
        "UPDATE breaks SET end=?, duration=? WHERE id=?",
        (now.isoformat(), dur, break_id)
    )
    conn.commit()
    return dur

def fetch_breaks(
    username_filter: str | None = None,
    date_from: date | None      = None,
    date_to:   date | None      = None,
    btype_filter: str | None    = None,
) -> pd.DataFrame:
    query  = "SELECT username, type, start, end, duration, date FROM breaks WHERE 1=1"
    params = []
    if username_filter and username_filter != "All":
        query += " AND username=?"; params.append(username_filter)
    if date_from:
        query += " AND date>=?"; params.append(date_from.isoformat())
    if date_to:
        query += " AND date<=?"; params.append(date_to.isoformat())
    if btype_filter and btype_filter != "All":
        query += " AND type=?";  params.append(btype_filter)
    query += " ORDER BY start DESC"
    df = pd.read_sql_query(query, conn, params=params)
    if not df.empty:
        df["start"]    = pd.to_datetime(df["start"]).dt.strftime("%Y-%m-%d %H:%M:%S")
        df["end"]      = pd.to_datetime(df["end"], errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")
        df["duration"] = df["duration"].apply(lambda x: f"{x:.2f} min" if pd.notna(x) else "In Progress")
        df.columns     = ["Employee", "Break Type", "Start Time", "End Time", "Duration", "Date"]
    return df

def get_all_usernames() -> list[str]:
    c.execute("SELECT DISTINCT name FROM users WHERE role='employee'")
    return ["All"] + [r[0] for r in c.fetchall()]

def df_to_csv(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_csv(buf, index=False)
    return buf.getvalue()

# ─── SESSION STATE ───────────────────────────────────────────────────────────
for key, val in [
    ("logged_in", False),
    ("user_id",   None),
    ("username",  ""),
    ("role",      ""),
    ("page",      "login"),
]:
    if key not in st.session_state:
        st.session_state[key] = val

# ─── SIDEBAR ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## ☕ Break Tracker")
    st.markdown("---")
    if st.session_state.logged_in:
        st.markdown(f"**👤 {st.session_state.username}**")
        st.markdown(f"🏷️ Role: `{st.session_state.role.capitalize()}`")
        st.markdown(f"📅 {date.today().strftime('%d %b %Y')}")
        st.markdown("---")
        if st.button("🚪 Logout", use_container_width=True):
            for k in ["logged_in", "user_id", "username", "role"]:
                st.session_state[k] = False if k == "logged_in" else None if k == "user_id" else ""
            st.session_state.page = "login"
            st.rerun()
    else:
        st.markdown("Please login to continue.")

# ─── LOGIN PAGE ──────────────────────────────────────────────────────────────
def login_page():
    st.markdown("<h1 style='text-align:center;color:#2d3436;'>☕ Break Tracker</h1>", unsafe_allow_html=True)
    st.markdown("<p style='text-align:center;color:#636e72;'>Workplace break management system</p>", unsafe_allow_html=True)
    st.markdown("<br>", unsafe_allow_html=True)

    tab_login, tab_register = st.tabs(["🔑 Login", "📝 Register"])

    with tab_login:
        col1, col2, col3 = st.columns([1, 2, 1])
        with col2:
            with st.container():
                st.markdown("#### Login to your account")
                name = st.text_input("Full Name", key="login_name", placeholder="Enter your name")
                pwd  = st.text_input("Password", type="password", key="login_pwd", placeholder="Enter your password")
                st.markdown("<br>", unsafe_allow_html=True)
                if st.button("Login", use_container_width=True, type="primary"):
                    if not name or not pwd:
                        st.error("Please enter both name and password.")
                    else:
                        user = authenticate(name.strip(), pwd)
                        if user:
                            st.session_state.update({
                                "logged_in": True,
                                "user_id":   user[0],
                                "username":  user[1],
                                "role":      user[2],
                                "page":      "employee" if user[2] == "employee" else "admin",
                            })
                            st.rerun()
                        else:
                            st.error("Invalid name or password.")

                st.info("🔐 Default admin — Name: **Admin** | Password: **admin123**")

    with tab_register:
        col1, col2, col3 = st.columns([1, 2, 1])
        with col2:
            st.markdown("#### Create a new account")
            r_name  = st.text_input("Full Name", key="reg_name", placeholder="Your full name")
            r_role  = st.selectbox("Role", ["employee", "admin"], key="reg_role")
            r_pwd   = st.text_input("Password", type="password", key="reg_pwd", placeholder="Choose a password")
            r_cpwd  = st.text_input("Confirm Password", type="password", key="reg_cpwd", placeholder="Repeat password")
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("Register", use_container_width=True, type="primary"):
                if not r_name or not r_pwd:
                    st.error("Name and password are required.")
                elif r_pwd != r_cpwd:
                    st.error("Passwords do not match.")
                elif len(r_pwd) < 4:
                    st.error("Password must be at least 4 characters.")
                else:
                    if register_user(r_name.strip(), r_role, r_pwd):
                        st.success("✅ Account created! Please login.")
                    else:
                        st.error("Registration failed — name may already exist.")

# ─── EMPLOYEE PAGE ───────────────────────────────────────────────────────────
def employee_page():
    uid      = st.session_state.user_id
    username = st.session_state.username

    st.markdown(f"<h2>👋 Welcome, {username}!</h2>", unsafe_allow_html=True)
    st.markdown(f"<p style='color:#636e72;'>Today: {date.today().strftime('%A, %d %B %Y')}</p>", unsafe_allow_html=True)

    active = get_active_break(uid)

    # Active break banner
    if active:
        brid, btype, bstart = active
        elapsed = round((datetime.now() - datetime.fromisoformat(bstart)).total_seconds() / 60, 1)
        st.markdown(
            f"<div class='active-break-banner'>🔴 Active Break: {btype} &nbsp;|&nbsp; Started: "
            f"{datetime.fromisoformat(bstart).strftime('%H:%M:%S')} &nbsp;|&nbsp; Elapsed: {elapsed} min</div>",
            unsafe_allow_html=True
        )

    # Today's summary metrics
    today_df = fetch_breaks(username_filter=username, date_from=date.today(), date_to=date.today())
    total_breaks = len(today_df)
    completed    = today_df[today_df["Duration"] != "In Progress"] if not today_df.empty else pd.DataFrame()
    total_time   = 0.0
    if not completed.empty:
        total_time = completed["Duration"].str.replace(" min", "").astype(float).sum()

    col1, col2, col3 = st.columns(3)
    col1.metric("Breaks Today",     total_breaks)
    col2.metric("Total Break Time", f"{total_time:.1f} min")
    col3.metric("Active Break",     "Yes 🔴" if active else "No 🟢")

    st.markdown("---")
    st.markdown("<div class='section-header'>Select Break Type</div>", unsafe_allow_html=True)

    # Break type selector — shown as buttons in a grid
    selected_label = st.selectbox(
        "Break Type",
        list(BREAK_TYPES.keys()),
        disabled=bool(active),
        label_visibility="collapsed",
    )
    selected_type = BREAK_TYPES[selected_label]

    col_start, col_end = st.columns(2)

    with col_start:
        if st.button(
            "▶ Start Break",
            use_container_width=True,
            type="primary",
            disabled=bool(active),
        ):
            start_break(uid, username, selected_type)
            st.success(f"✅ {selected_type} started at {datetime.now().strftime('%H:%M:%S')}")
            st.rerun()

    with col_end:
        if st.button(
            "⏹ End Break",
            use_container_width=True,
            disabled=not active,
        ):
            if active:
                dur = end_break(active[0], active[2])
                st.success(f"✅ Break ended! Duration: **{dur:.2f} min**")
                st.rerun()

    st.markdown("---")
    # Today's break history
    st.markdown("<div class='section-header'>My Breaks Today</div>", unsafe_allow_html=True)
    if today_df.empty:
        st.info("No breaks recorded today.")
    else:
        st.dataframe(today_df, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇ Download My Breaks (CSV)",
            data=df_to_csv(today_df),
            file_name=f"my_breaks_{username}_{date.today()}.csv",
            mime="text/csv",
        )

# ─── ADMIN PAGE ──────────────────────────────────────────────────────────────
def admin_page():
    st.markdown("<h2>🛡️ Admin Dashboard</h2>", unsafe_allow_html=True)

    # ── Filters ──────────────────────────────────────────────────────────────
    st.markdown("<div class='section-header'>🔍 Filters</div>", unsafe_allow_html=True)
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        employees = get_all_usernames()
        emp_filter = st.selectbox("Employee", employees)

    with col2:
        period = st.selectbox("Quick Filter", ["Custom", "Today", "This Week", "This Month", "Last 30 Days"])

    today = date.today()
    if period == "Today":
        d_from, d_to = today, today
    elif period == "This Week":
        d_from = today - timedelta(days=today.weekday())
        d_to   = today
    elif period == "This Month":
        d_from = today.replace(day=1)
        d_to   = today
    elif period == "Last 30 Days":
        d_from = today - timedelta(days=30)
        d_to   = today
    else:
        d_from = d_to = None

    with col3:
        if period == "Custom":
            d_from = st.date_input("From Date", value=today - timedelta(days=7))
        else:
            st.date_input("From Date", value=d_from, disabled=True)

    with col4:
        all_types = ["All"] + list(BREAK_TYPES.values())
        btype_filter = st.selectbox("Break Type", all_types)

    if period != "Custom":
        st.date_input("To Date", value=d_to, disabled=True, key="to_date_display")
    else:
        d_to = st.date_input("To Date", value=today, key="to_date_pick")

    # ── Fetch data ────────────────────────────────────────────────────────────
    df = fetch_breaks(
        username_filter=emp_filter if emp_filter != "All" else None,
        date_from=d_from,
        date_to=d_to,
        btype_filter=btype_filter if btype_filter != "All" else None,
    )

    # ── Summary metrics ───────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("<div class='section-header'>📊 Summary</div>", unsafe_allow_html=True)

    total_records = len(df)
    completed_df  = df[df["Duration"] != "In Progress"] if not df.empty else pd.DataFrame()
    total_min     = 0.0
    avg_min       = 0.0
    if not completed_df.empty:
        mins      = completed_df["Duration"].str.replace(" min", "").astype(float)
        total_min = mins.sum()
        avg_min   = mins.mean()

    unique_emp   = df["Employee"].nunique() if not df.empty else 0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Records",     total_records)
    c2.metric("Unique Employees",  unique_emp)
    c3.metric("Total Break Time",  f"{total_min:.1f} min")
    c4.metric("Avg Break Duration",f"{avg_min:.1f} min")

    # ── Data table ────────────────────────────────────────────────────────────
    st.markdown("---")
    st.markdown("<div class='section-header'>📋 Break Records</div>", unsafe_allow_html=True)

    if df.empty:
        st.info("No records found for the selected filters.")
    else:
        st.dataframe(df, use_container_width=True, hide_index=True)

        col_dl1, col_dl2, _ = st.columns([1, 1, 3])
        with col_dl1:
            st.download_button(
                "⬇ Download CSV",
                data=df_to_csv(df),
                file_name=f"break_records_{d_from}_to_{d_to}.csv",
                mime="text/csv",
                type="primary",
            )

    # ── Per-employee breakdown ────────────────────────────────────────────────
    if not df.empty and emp_filter == "All":
        st.markdown("---")
        st.markdown("<div class='section-header'>👥 Per-Employee Summary</div>", unsafe_allow_html=True)

        completed = df[df["Duration"] != "In Progress"].copy()
        if not completed.empty:
            completed["Duration_num"] = completed["Duration"].str.replace(" min", "").astype(float)
            summary = (
                completed.groupby("Employee")
                .agg(
                    Total_Breaks   =("Duration_num", "count"),
                    Total_Minutes  =("Duration_num", "sum"),
                    Avg_Minutes    =("Duration_num", "mean"),
                )
                .round(2)
                .reset_index()
                .sort_values("Total_Minutes", ascending=False)
            )
            summary.columns = ["Employee", "Total Breaks", "Total Minutes", "Avg Duration (min)"]
            st.dataframe(summary, use_container_width=True, hide_index=True)

        # Break type distribution
        st.markdown("---")
        st.markdown("<div class='section-header'>🥧 Break Type Distribution</div>", unsafe_allow_html=True)
        type_dist = df.groupby("Break Type").size().reset_index(name="Count").sort_values("Count", ascending=False)
        st.dataframe(type_dist, use_container_width=True, hide_index=True)

# ─── ROUTER ──────────────────────────────────────────────────────────────────
if not st.session_state.logged_in:
    login_page()
elif st.session_state.role == "admin":
    admin_page()
else:
    employee_page()
	
	
	
	
	