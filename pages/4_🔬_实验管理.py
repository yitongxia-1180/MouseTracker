import streamlit as st
import pandas as pd
import sqlite3
import json
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from ops.log_experiment import log_experiment
from ops.get_inventory import get_inventory
from utils.auth import require_login

st.set_page_config(page_title="实验管理", page_icon="🔬", layout="wide")
user = require_login()
operator_name = user.get("display_name") or user.get("username", "")
st.title("🔬 实验管理")

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

@st.cache_data(ttl=10)
def load_alive_mice():
    r = get_inventory()
    if not r["success"]:
        return []
    ids = []
    for ctype, cages in r["data"].items():
        for cage_id, mice in cages.items():
            ids.extend([m["ID"] for m in mice])
    return sorted(ids)

@st.cache_data(ttl=5)
def load_experiments():
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM experiments ORDER BY date DESC")
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception as e:
        return []

def load_participants(exp_id: str):
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT mouse_id, role FROM experiment_participants WHERE exp_id = ?",
            (exp_id,)
        )
        rows = cursor.fetchall()
        conn.close()
        return rows
    except Exception:
        return []

# ── 布局 ──────────────────────────────────────
reg_tab, history_tab = st.tabs(["📝 登记新实验", "📋 历史实验"])

# ──────────────────────────────────────────────
# Tab 1：登记表单
# ──────────────────────────────────────────────
with reg_tab:
    alive_mice = load_alive_mice()

    with st.form("form_experiment"):
        col_l, col_r = st.columns(2)

        with col_l:
            exp_type = st.text_input("实验类型 *", placeholder="如 社交行为测试 / 旷场测试 / 钙成像")
            exp_date = st.date_input("实验日期")

        with col_r:
            participants_raw = st.multiselect(
                "参与小鼠（可多选）",
                alive_mice,
                help="从当前活体鼠中选择"
            )

        st.markdown("**参与鼠角色分配**")
        roles = {}
        if participants_raw:
            role_cols = st.columns(min(len(participants_raw), 4))
            for i, mid in enumerate(participants_raw):
                with role_cols[i % len(role_cols)]:
                    roles[mid] = st.selectbox(
                        mid, ["Subject", "Partner", "Control", "其他"],
                        key=f"role_{mid}"
                    )

        st.markdown("**实验参数（JSON 弹性字段）**")
        details_text = st.text_area(
            "以 JSON 格式填写实验细节（可留空）",
            placeholder='{"录像时长": "15分钟", "光照": "红光 20 lux"}',
            height=100
        )

        submitted = st.form_submit_button("💾 提交实验记录", type="primary")

        if submitted:
            if not exp_type.strip():
                st.error("请填写实验类型。")
            elif not participants_raw:
                st.error("请至少选择一只参与鼠。")
            else:
                try:
                    exp_details = json.loads(details_text) if details_text.strip() else {}
                except json.JSONDecodeError:
                    st.error("实验细节格式不正确，请检查 JSON 语法。")
                    st.stop()

                mice_roles = [{"mouse_id": mid, "role": roles.get(mid, "Subject")} for mid in participants_raw]
                r = log_experiment(
                    exp_type=exp_type.strip(),
                    mice_roles=mice_roles,
                    exp_details=exp_details,
                    date=exp_date.isoformat(),
                    operator=operator_name,
                )
                if r["success"]:
                    st.success(r["message"])
                    st.cache_data.clear()
                    st.rerun()
                else:
                    st.error(r["message"])

# ──────────────────────────────────────────────
# Tab 2：历史记录
# ──────────────────────────────────────────────
with history_tab:
    exps = load_experiments()

    if not exps:
        st.info("暂无实验记录。")
    else:
        # 概览表格
        df_cols = ["exp_id", "exp_type", "date"]
        df = pd.DataFrame(exps)[df_cols] if exps else pd.DataFrame()
        df.columns = ["实验编号", "实验类型", "日期"]

        selected_exp = st.selectbox("选择实验查看详情", [""] + [e["exp_id"] for e in exps])

        st.dataframe(df, use_container_width=True, hide_index=True)

        if selected_exp:
            st.markdown("---")
            exp_data = next((e for e in exps if e["exp_id"] == selected_exp), None)
            if exp_data:
                c1, c2 = st.columns(2)
                c1.markdown(f"**实验编号：** `{exp_data['exp_id']}`")
                c1.markdown(f"**实验类型：** {exp_data['exp_type']}")
                c2.markdown(f"**日期：** {exp_data['date']}")

                if exp_data.get("details"):
                    try:
                        details = json.loads(exp_data["details"])
                        st.markdown("**实验参数：**")
                        st.json(details)
                    except Exception:
                        st.write(exp_data["details"])

                participants = load_participants(selected_exp)
                if participants:
                    st.markdown("**参与小鼠：**")
                    pdf = pd.DataFrame(participants, columns=["鼠号", "角色"])
                    st.dataframe(pdf, use_container_width=True, hide_index=True)
