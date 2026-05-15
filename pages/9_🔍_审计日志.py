import streamlit as st
import sqlite3
import os
import sys
import json
import pandas as pd
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from utils.auth import require_login, has_role

st.set_page_config(page_title="审计日志", page_icon="🔍", layout="wide")
user = require_login()
operator_name = user.get("display_name") or user.get("username", "")
is_admin = has_role("admin")
is_super = has_role("super_admin")

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

st.title("🔍 审计日志")
st.caption(
    "鼠群事件 = events 表（小鼠相关操作）；系统审计 = audit_logs 表（登录、用户、设置、备份等账户级操作）。"
)

tab_evt, tab_sys = st.tabs(["🐭 鼠群事件", "🛡️ 系统审计"])


# ═══════════════════════════════════════════════════════════════
# Tab 1：鼠群事件（events 表）
# ═══════════════════════════════════════════════════════════════
with tab_evt:
    col1, col2, col3, col4 = st.columns([2, 2, 2, 1])
    with col1:
        e_from = st.date_input("开始日期", value=date.today() - timedelta(days=30),
                               key="e_from")
    with col2:
        e_to = st.date_input("结束日期", value=date.today(), key="e_to")
    with col3:
        evt_filter = st.text_input("事件类型（模糊匹配，可留空）",
                                   placeholder="如：转移", key="e_type")
    with col4:
        st.markdown("<br>", unsafe_allow_html=True)
        e_search = st.button("🔎 查询事件", type="primary", use_container_width=True,
                             key="e_search_btn")

    if is_admin:
        scope = st.radio("查询范围", ["仅自己", "全组", "全部"], horizontal=True,
                         index=2, key="e_scope")
    else:
        scope = "仅自己"

    if e_search:
        try:
            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            c = conn.cursor()

            c.execute("PRAGMA table_info(events)")
            evt_cols = {r[1] for r in c.fetchall()}
            has_operator = "operator" in evt_cols

            filters = ["e.date >= ?", "e.date <= ?"]
            params = [e_from.isoformat(), e_to.isoformat()]

            if scope == "仅自己":
                filters.append("e.operator = ?")
                params.append(operator_name)
            elif scope == "全组":
                user_group = user.get("group_name", "") or ""
                if user_group:
                    c.execute(
                        "SELECT display_name FROM users WHERE group_name = ? "
                        "AND display_name IS NOT NULL",
                        (user_group,)
                    )
                    members = [r[0] for r in c.fetchall()]
                    if members:
                        ph = ",".join("?" * len(members))
                        filters.append(f"e.operator IN ({ph})")
                        params.extend(members)

            if evt_filter.strip():
                filters.append("e.event_category LIKE ?")
                params.append(f"%{evt_filter.strip()}%")

            where = " AND ".join(filters)
            op_col = "e.operator," if has_operator else ""
            query = f"""
                SELECT e.date, e.event_category, e.mouse_id, {op_col} e.details
                FROM events e WHERE {where}
                ORDER BY e.date DESC, e.id DESC LIMIT 500
            """
            c.execute(query, params)
            rows = [dict(r) for r in c.fetchall()]
            conn.close()
        except Exception as ex:
            st.error(f"查询失败：{ex}")
            rows = []

        if not rows:
            st.info("没有符合条件的事件记录。")
        else:
            def fmt_details(d):
                if not d:
                    return ""
                try:
                    obj = json.loads(d)
                    return "  ·  ".join(f"{k}: {v}" for k, v in obj.items())
                except Exception:
                    return str(d)

            df = pd.DataFrame(rows)
            if "details" in df.columns:
                df["details"] = df["details"].apply(fmt_details)
            df = df.rename(columns={
                "date": "日期", "event_category": "事件类型", "mouse_id": "鼠号",
                "operator": "操作人", "details": "详情",
            })
            st.caption(f"共 {len(df)} 条记录（最多显示 500 条）")
            st.dataframe(df, use_container_width=True, hide_index=True)
            csv_data = df.to_csv(index=False).encode("utf-8-sig")
            st.download_button(
                "⬇️ 导出 CSV", data=csv_data,
                file_name=f"events_{e_from}_{e_to}.csv", mime="text/csv",
                key="e_dl"
            )
    else:
        st.info("请设置筛选条件后点击「🔎 查询事件」。")


# ═══════════════════════════════════════════════════════════════
# Tab 2：系统审计日志（audit_logs 表）
# ═══════════════════════════════════════════════════════════════
with tab_sys:
    if not is_admin:
        st.info("系统审计日志仅管理员可见。")
    else:
        from ops.audit_log import query as query_audit

        s_col1, s_col2, s_col3, s_col4 = st.columns([2, 2, 2, 1])
        with s_col1:
            s_from = st.date_input("开始日期", value=date.today() - timedelta(days=30),
                                   key="s_from")
        with s_col2:
            s_to = st.date_input("结束日期", value=date.today(), key="s_to")
        with s_col3:
            s_action = st.text_input("操作类型（模糊匹配，可留空）",
                                     placeholder="如：login_ / user_ / settings_",
                                     key="s_action")
        with s_col4:
            st.markdown("<br>", unsafe_allow_html=True)
            s_search = st.button("🔎 查询审计", type="primary",
                                 use_container_width=True, key="s_search_btn")

        s_actor = st.text_input("操作人（精确匹配，留空=全部）",
                                placeholder="如：admin / 张三", key="s_actor")

        st.caption(
            "常见 action：login_success / login_failed / login_locked / logout / "
            "user_create / user_approve / user_reject / user_update / user_unlock / "
            "password_change / password_reset / register_request / "
            "settings_update / breeding_stages_update / backup_download / "
            "cage_soft_delete / cage_restore / cage_purge / "
            "mouse_restore / mouse_purge / cascade_rename_operator"
        )

        if s_search:
            rows = query_audit(
                date_from=s_from.isoformat(),
                date_to=s_to.isoformat(),
                actor=s_actor.strip() or None,
                action=s_action.strip() or None,
                limit=1000,
            )
            if not rows:
                st.info("没有符合条件的审计记录。")
            else:
                df = pd.DataFrame(rows)
                df["success"] = df["success"].map({1: "✅", 0: "❌"})
                df = df.rename(columns={
                    "timestamp": "时间", "actor": "操作人",
                    "action": "操作", "target": "目标对象",
                    "success": "结果", "detail": "详情",
                })
                cols_order = ["时间", "操作人", "操作", "目标对象", "结果", "详情"]
                df = df[[c for c in cols_order if c in df.columns]]
                st.caption(f"共 {len(df)} 条记录（最多 1000 条）")
                st.dataframe(df, use_container_width=True, hide_index=True)
                csv_data = df.to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    "⬇️ 导出 CSV", data=csv_data,
                    file_name=f"audit_{s_from}_{s_to}.csv", mime="text/csv",
                    key="s_dl"
                )
        else:
            st.info("请设置筛选条件后点击「🔎 查询审计」。")
