import streamlit as st
import sys
import os
import sqlite3
from datetime import datetime, timedelta, date

sys.path.insert(0, os.path.dirname(__file__))

st.set_page_config(
    page_title="MouseTracker",
    page_icon="🐁",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ── 启动时运行迁移 + 确认默认管理员 ──────────────
from utils.auth import require_login
user = require_login()

from ops.get_inventory import get_inventory
from ops.check_db import check_database_integrity
from ops.manage_settings import get_setting, get_setting_int, set_setting
from ops.manage_todos import get_active_todos, count_active_todos

# Lab name is set once on first super_admin login (or via Settings page).
# Stored in the settings table under key 'lab_name'. Empty = unset.
LAB_NAME = (get_setting("lab_name", "") or "").strip()

# ─────────────────────────────────────────────────────


@st.dialog("首次设置 — 实验室名称", width="large")
def first_run_setup():
    st.markdown("欢迎！这是 MouseTracker 在本机的第一次启动。")
    st.markdown("请填写一个实验室/课题组名称，它将显示在页面标题和浏览器标签页上。")
    lab = st.text_input(
        "实验室名称",
        placeholder="例如：张三课题组 / Smith Lab",
        max_chars=50,
    )
    col_save, col_skip = st.columns(2)
    if col_save.button("保存", type="primary", use_container_width=True):
        name = lab.strip()
        if not name:
            st.warning("请输入名称，或点「跳过」。")
        else:
            r = set_setting("lab_name", name)
            if r.get("success"):
                st.success(f"已设置：{name}。后续可在「设置与待办」中修改。")
                st.session_state["_lab_name_setup_done"] = True
                st.rerun()
            else:
                st.error(r.get("message", "保存失败"))
    if col_skip.button("跳过", use_container_width=True):
        st.session_state["_lab_name_setup_done"] = True
        st.rerun()


@st.dialog("欢迎使用 MouseTracker 🐁", width="large")
def show_tutorial():
    st.markdown("""
### 🚀 8 大核心功能一览

| # | 功能 | 说明 |
|---|---|---|
| 1 | **🐭 批量登记** | 同窝快速登记（快速模式）或逐只详情卡片（详细模式） |
| 2 | **🏷️ 鼠号展示** | 每人可选「耳标优先」或「自动编号 #」两种风格 |
| 3 | **🌐 全局搜索** | 侧边栏随时搜索鼠号、笼号、备注、基因名称 |
| 4 | **🔍 审计日志** | 查看操作历史；管理员可查看全组记录 |
| 5 | **🧬 基因推断** | 亲本全纯合时自动推断后代基因型（标记为斜体） |
| 6 | **🍼 繁育跟踪** | 笼位页面追踪每窝进度：合笼→确认怀孕→产仔→离乳 |
| 7 | **💾 数据备份** | 管理员一键下载 SQLite 数据库，记录备份历史 |
| 8 | **📊 统计看板** | 活体总数、性别比、基因分布、月度趋势图表 |

---
**快速上手**：先去「🐁 笼位管理」建立笼位，再登记小鼠，然后用「⚡ 快捷指令」完成日常操作。

📚 完整说明请前往「说明书」页面。
""")
    if st.button("开始使用", type="primary", use_container_width=True):
        st.session_state["_tutorial_shown"] = True
        st.rerun()


# First-run setup: only super_admin sees it, only when lab_name is empty.
# Once saved (or skipped), session_state guards against re-prompting; once
# saved to the DB it never appears again on any session.
if (not LAB_NAME
        and user.get("role") == "super_admin"
        and not st.session_state.get("_lab_name_setup_done")):
    first_run_setup()

# Show tutorial on first login per session
if not st.session_state.get("_tutorial_shown"):
    show_tutorial()

_title_suffix   = f" — {LAB_NAME}" if LAB_NAME else ""
_caption_prefix = f"{LAB_NAME} · "  if LAB_NAME else ""
st.title(f"🐁 MouseTracker{_title_suffix} 实验室管理系统")
st.caption(f"{_caption_prefix}神经生物学小鼠生命周期管理")
st.markdown("---")

# ── 加载库存数据 ──────────────────────────────
inv_result = get_inventory()
inventory = inv_result.get("data", {}) if inv_result["success"] else {}

# ── 统计数字 ──────────────────────────────────
total_mice = 0
breeding_cages = 0
experiment_mice = 0

for c_type, cages in inventory.items():
    for cage_id, mice_list in cages.items():
        total_mice += len(mice_list)
        if c_type.lower() == "breeding":
            breeding_cages += 1
        if c_type.lower() == "experiment":
            experiment_mice += len(mice_list)

todo_count = count_active_todos()

col1, col2, col3, col4 = st.columns(4)
col1.metric("🐭 活体总数", f"{total_mice} 只")
col2.metric("🏠 繁育笼数", f"{breeding_cages} 笼")
col3.metric("🔬 实验鼠数", f"{experiment_mice} 只")
col4.metric("📋 待办事项", f"{todo_count} 条",
            delta=f"{todo_count} 条未完成" if todo_count > 0 else None,
            delta_color="off")

st.markdown("---")

# ── 待办提醒（被动展示） ──────────────────────
active_todos = get_active_todos()
if active_todos:
    today_str = date.today().isoformat()
    overdue = [t for t in active_todos if t.get("due_date") and t["due_date"] < today_str]
    due_today = [t for t in active_todos if t.get("due_date") == today_str]

    if overdue:
        with st.expander(f"🔴 逾期待办 ({len(overdue)} 条)", expanded=True):
            for t in overdue:
                mice_str = (f"  🐭 {', '.join(t['linked_mice'][:4])}"
                            + ("…" if len(t['linked_mice']) > 4 else "")) if t.get("linked_mice") else ""
                st.warning(f"**{t['title']}**  —  截止 {t['due_date']}{mice_str}")

    if due_today:
        with st.expander(f"🟡 今日到期 ({len(due_today)} 条)", expanded=True):
            for t in due_today:
                mice_str = (f"  🐭 {', '.join(t['linked_mice'][:4])}"
                            + ("…" if len(t['linked_mice']) > 4 else "")) if t.get("linked_mice") else ""
                st.info(f"**{t['title']}**{mice_str}")

# ── 智能待办 ──────────────────────────────────
st.subheader("📋 智能提醒")

DB_PATH = os.path.join(os.path.dirname(__file__), 'mouse_tracker.db')

wean_age = get_setting_int("wean_age_days", 21)
wean_window = 7  # show for 7-day window (wean_age to wean_age+7)

todo_wean = []
todo_adult = []

try:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("PRAGMA table_info(mice)")
    cols = [c[1] for c in cursor.fetchall()]
    status_filter = "AND (m.status = 'Alive' OR m.status IS NULL)" if 'status' in cols else ""
    deleted_filter = "AND m.deleted_at IS NULL" if 'deleted_at' in cols else ""

    today = datetime.now().date()

    # 待离乳：出生 wean_age 到 wean_age+wean_window 天且在 breeding 笼
    wean_min = (today - timedelta(days=wean_age + wean_window)).isoformat()
    wean_max = (today - timedelta(days=wean_age)).isoformat()
    cursor.execute(f"""
        SELECT m.mouse_id, m.dob, m.current_cage
        FROM mice m
        LEFT JOIN cages c ON m.current_cage = c.cage_id
        WHERE m.dob BETWEEN ? AND ?
          AND c.cage_type = 'breeding'
          {status_filter} {deleted_filter}
    """, (wean_min, wean_max))
    todo_wean = [dict(r) for r in cursor.fetchall()]

    # 适龄实验：满 8 周（56 天）且仍在 holding/breeding 笼
    day56 = (today - timedelta(days=56)).isoformat()
    cursor.execute(f"""
        SELECT m.mouse_id, m.dob, m.current_cage, c.cage_type
        FROM mice m
        LEFT JOIN cages c ON m.current_cage = c.cage_id
        WHERE m.dob <= ?
          AND (c.cage_type IN ('holding', 'breeding') OR c.cage_type IS NULL)
          {status_filter} {deleted_filter}
    """, (day56,))
    todo_adult = [dict(r) for r in cursor.fetchall()]

    conn.close()
except Exception as e:
    st.warning(f"待办数据加载失败：{e}")

import pandas as pd

tab_wean, tab_adult = st.tabs([
    f"🍼 待离乳 ({len(todo_wean)} 只)",
    f"🎓 适龄实验鼠 ({len(todo_adult)} 只)"
])

with tab_wean:
    if todo_wean:
        df = pd.DataFrame(todo_wean)
        df.columns = ["鼠号", "出生日期", "当前笼位"]
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info(f"暂无需要离乳的仔鼠（日龄 {wean_age}–{wean_age + wean_window} 天）。")

with tab_adult:
    if todo_adult:
        df = pd.DataFrame(todo_adult)
        df.columns = ["鼠号", "出生日期", "当前笼位", "笼位类型"]
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("暂无适龄实验鼠（≥8周且仍在 holding/breeding 笼）。")

st.markdown("---")

# ── 数据库体检 ────────────────────────────────
st.subheader("🔧 数据库维护")
if st.button("运行数据库体检 & 自动修复"):
    with st.spinner("正在扫描..."):
        report = check_database_integrity(auto_fix_case=True)
    if report["success"]:
        if report["has_issues"]:
            st.warning(report["message"])
            for fix in report.get("fixes", []):
                st.write(fix)
        else:
            st.success(report["message"])
    else:
        st.error(report["message"])

st.markdown("---")
st.caption("MouseTracker LIMS v2.0 | 数据库就绪 🟢")
