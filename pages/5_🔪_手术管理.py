import streamlit as st
import pandas as pd
import sqlite3
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from ops.log_surgery import log_surgery
from ops.get_inventory import get_inventory
from utils.auth import require_login

st.set_page_config(page_title="手术管理", page_icon="🔪", layout="wide")
user = require_login()
operator_name = user.get("display_name") or user.get("username", "")
st.title("🔪 手术管理")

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
def load_surgeries():
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, mouse_id, date, surgery_type, brain_region,
                   virus_type, implant_type, coordinates, volume_titer, target
            FROM surgeries ORDER BY date DESC
        """)
        cols = [d[0] for d in cursor.description]
        rows = [dict(zip(cols, row)) for row in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


reg_tab, history_tab = st.tabs(["📝 登记手术", "📋 手术历史"])

# ──────────────────────────────────────────────
# Tab 1：登记表单
# ──────────────────────────────────────────────
with reg_tab:
    alive_mice = load_alive_mice()

    with st.form("form_surgery"):
        col_l, col_r = st.columns(2)

        with col_l:
            mouse_id = st.selectbox("小鼠编号 *", [""] + alive_mice, help="从活体鼠中选择")
            surgery_type = st.selectbox("手术类型 *", ["注射病毒", "埋置", "注射与埋置"])
            sdate = st.date_input("手术日期")

        with col_r:
            brain_region = st.text_input("脑区", placeholder="如 mPFC / VTA / 海马")
            coordinates = st.text_input("坐标", placeholder="AP: +1.8, ML: -0.4, DV: -2.5")
            target = st.text_input("目的", placeholder="如 投射神经元 / 多巴胺细胞")

        st.markdown("**注射参数**（注射类手术填写）")
        col_v1, col_v2 = st.columns(2)
        with col_v1:
            virus_type = st.text_input("病毒类型", placeholder="如 AAV-Syn-Cre")
        with col_v2:
            volume_titer = st.text_input("注射量/滴度", placeholder="如 300nl, 1E13 vg/ml")

        st.markdown("**埋置参数**（埋置类手术填写）")
        implant_type = st.text_input("植入物", placeholder="如 GRIN Lens / 光纤 / 套管")

        submitted = st.form_submit_button("💾 提交手术记录", type="primary")

        if submitted:
            if not mouse_id:
                st.error("请选择小鼠。")
            else:
                r = log_surgery(
                    mouse_id=mouse_id,
                    surgery_type=surgery_type,
                    date=sdate.isoformat(),
                    brain_region=brain_region or None,
                    coordinates=coordinates or None,
                    virus_type=virus_type or None,
                    implant_type=implant_type or None,
                    volume_titer=volume_titer or None,
                    target=target or None,
                    operator=operator_name,
                )
                if r["success"]:
                    st.success(r["message"])
                    st.cache_data.clear()
                    st.rerun()
                else:
                    st.error(r["message"])

# ──────────────────────────────────────────────
# Tab 2：手术历史
# ──────────────────────────────────────────────
with history_tab:
    surgeries = load_surgeries()

    if not surgeries:
        st.info("暂无手术记录。")
    else:
        fc1, fc2, fc3 = st.columns(3)
        with fc1:
            filter_mouse = st.text_input("按鼠号筛选", placeholder="如 YTAA-1")
        with fc2:
            filter_region = st.text_input("按脑区筛选", placeholder="如 mPFC")
        with fc3:
            filter_type = st.selectbox("按手术类型", ["全部", "注射病毒", "埋置", "注射与埋置"])

        filtered = surgeries
        if filter_mouse.strip():
            filtered = [s for s in filtered if filter_mouse.strip().upper() in s["mouse_id"]]
        if filter_region.strip():
            filtered = [s for s in filtered if s["brain_region"] and filter_region.strip() in s["brain_region"]]
        if filter_type != "全部":
            filtered = [s for s in filtered if s["surgery_type"] == filter_type]

        if not filtered:
            st.info("没有符合筛选条件的记录。")
        else:
            selected = st.selectbox("选择记录查看详情", [""] + [s["id"] for s in filtered])

            df = pd.DataFrame(filtered)[["id", "mouse_id", "date", "surgery_type", "brain_region", "virus_type", "implant_type"]]
            df.columns = ["编号", "鼠号", "日期", "类型", "脑区", "病毒", "植入物"]
            st.dataframe(df, use_container_width=True, hide_index=True)

            if selected:
                s = next((x for x in filtered if x["id"] == selected), None)
                if s:
                    st.markdown("---")
                    c1, c2, c3 = st.columns(3)
                    c1.markdown(f"**鼠号：** `{s['mouse_id']}`")
                    c1.markdown(f"**类型：** {s['surgery_type']}")
                    c2.markdown(f"**日期：** {s['date']}")
                    c2.markdown(f"**脑区：** {s['brain_region'] or '—'}")
                    c3.markdown(f"**坐标：** {s['coordinates'] or '—'}")
                    c3.markdown(f"**目的：** {s['target'] or '—'}")
                    if s["virus_type"] or s["volume_titer"]:
                        st.markdown(f"**病毒：** {s['virus_type'] or '—'} &nbsp;&nbsp; **剂量：** {s['volume_titer'] or '—'}")
                    if s["implant_type"]:
                        st.markdown(f"**植入物：** {s['implant_type']}")
