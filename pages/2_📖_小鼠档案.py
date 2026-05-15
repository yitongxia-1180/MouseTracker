import streamlit as st
import pandas as pd
import sys
import os
import json
from datetime import datetime, date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from utils.auth import require_login, current_user
from ops.get_mouse_history import get_mouse_history
from ops.add_genotype import add_genotype
from ops.log_death import log_death
from ops.get_inventory import get_inventory
from ops.manage_labels import get_labels, add_label, delete_label, LABEL_TYPES

import sqlite3
db_path = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

st.set_page_config(page_title="小鼠编年史", page_icon="📖", layout="wide")
user = require_login()
operator_name = user.get("display_name") or user.get("username", "")

st.title("📖 小鼠编年史")

# ── 搜索框 ────────────────────────────────────
@st.cache_data(ttl=10)
def load_all_ids():
    r = get_inventory()
    if not r["success"]:
        return []
    return sorted([
        m["ID"]
        for ctype, cages in r["data"].items()
        for cage_id, mice in cages.items()
        for m in mice
    ])

all_ids = load_all_ids()

use_manual = st.checkbox("手动输入鼠号（而非从列表选择）")

if use_manual:
    mouse_id_input = st.text_input("输入鼠号", placeholder="如 YTAA-1")
elif all_ids:
    mouse_id_input = st.selectbox("选择小鼠", [""] + all_ids,
                                   help="输入关键词可快速定位")
else:
    st.info("数据库中没有活体小鼠，请手动输入鼠号。")
    mouse_id_input = st.text_input("输入鼠号", placeholder="如 YTAA-1")

if not mouse_id_input or not mouse_id_input.strip():
    st.info("请输入或选择鼠号后查看编年史。")
    st.stop()

mouse_id = mouse_id_input.strip().upper()
# Basic sanity: mouse IDs can only contain letters, digits, and hyphens
import re
if not re.match(r'^[A-Z0-9][A-Z0-9\-]*$', mouse_id):
    st.error("鼠号格式有误（只允许大写字母、数字和连字符）。")
    st.stop()

with st.spinner(f"正在加载 {mouse_id} 的档案..."):
    history = get_mouse_history(mouse_id)

if not history["success"]:
    st.error(history["message"])
    st.stop()

info = history["basic_info"]
timeline = history["timeline"]

# ── 档案卡片 ──────────────────────────────────
st.markdown("---")
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("🆔 鼠号", info.get("mouse_id", "—"))
c2.metric("⚥ 性别", info.get("sex") or "未登记")

dob = info.get("dob")
if dob:
    try:
        days = (datetime.now() - datetime.strptime(dob, "%Y-%m-%d")).days
        age_str = f"{days // 7}周 {days % 7}天"
    except ValueError:
        age_str = "日期格式错误"
else:
    age_str = "未知"
c3.metric("🎂 年龄", age_str)
c4.metric("📍 当前笼位", info.get("current_cage") or "未分配")

status = info.get("status", "Alive")
status_display = "💀 Dead" if status == "Dead" else "✅ Alive"
c5.metric("💉 状态", status_display)

# ── 基因型摘要 ────────────────────────────────
try:
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT gene_name, zygosity FROM genotypes WHERE mouse_id = ?", (mouse_id,))
    geno_rows = cursor.fetchall()
    conn.close()
    if geno_rows:
        geno_str = "  |  ".join([f"**{g}** ({z or '未知'})" for g, z in geno_rows])
        st.markdown(f"🧬 **基因型：** {geno_str}")
    else:
        st.markdown("🧬 **基因型：** WT / 未鉴定")
except Exception:
    pass

# ── 标签/编号展示 ─────────────────────────────
labels = get_labels(mouse_id)
if labels:
    label_parts = [f"**{l['label_type']}** {l['label_value']}" for l in labels]
    st.markdown("🏷️ **编号/标签：** " + "  ·  ".join(label_parts))
else:
    st.markdown("🏷️ **编号/标签：** ⚠️ 暂无（未设置耳标或其他外部编号）")

st.markdown("---")

# ── 时间轴 ────────────────────────────────────
st.subheader(f"📅 编年史（共 {len(timeline)} 条记录）")

CATEGORY_COLORS = {
    "基础档案":     ("🔵", "#1E90FF"),
    "基因型":       ("🟣", "#9B59B6"),
    "日常操作":     ("⚪", "#888888"),
    "手术":         ("🔴", "#E74C3C"),
    "行为/成像实验": ("🟢", "#27AE60"),
}

if not timeline:
    st.info("该小鼠暂无任何事件记录。")
else:
    for event in reversed(timeline):
        cat = event.get("category", "日常操作")
        emoji, color = CATEGORY_COLORS.get(cat, ("⚪", "#888888"))
        title = event.get("title", "")
        evt_date = event.get("date", "—")
        details = event.get("details", {})

        with st.container():
            header_col, detail_col = st.columns([1, 3])
            with header_col:
                st.markdown(
                    f"<div style='border-left: 4px solid {color}; padding-left: 8px;'>"
                    f"<b style='color:{color}'>{emoji} {cat}</b><br>"
                    f"<span style='font-size:0.85em; color:#666'>{evt_date}</span>"
                    f"</div>",
                    unsafe_allow_html=True
                )
            with detail_col:
                st.markdown(f"**{title}**")
                if details:
                    detail_str = "  ·  ".join([f"{k}: {v}" for k, v in details.items()])
                    st.caption(detail_str)
            st.markdown("<hr style='margin:4px 0; border-color:#eee'>", unsafe_allow_html=True)

# ── 侧边栏快捷操作 ────────────────────────────
with st.sidebar:
    st.header(f"⚙️ {mouse_id} 快捷操作")

    if info.get("status") == "Dead":
        st.error("该小鼠已死亡，无法执行操作。")
    elif info.get("deleted_at") and user.get("role") != "super_admin":
        st.error("该小鼠已在回收站中，仅超级管理员可编辑。")
    else:
        with st.expander("🧬 追加基因型"):
            # Show existing genotypes as hint
            try:
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()
                cursor.execute("SELECT gene_name, zygosity FROM genotypes WHERE mouse_id = ?", (mouse_id,))
                existing_genes = cursor.fetchall()
                conn.close()
                if existing_genes:
                    gene_hint = "  ·  ".join([f"{g}: {z or '未知'}" for g, z in existing_genes])
                    st.caption(f"已登记基因：{gene_hint}（重复添加将更新合子型和日期）")
            except Exception:
                pass

            with st.form("form_geno"):
                gene = st.text_input("基因名称", placeholder="如 Cre")
                zygo = st.selectbox("合子型", ["杂合", "纯合", "未鉴定"])
                test_date = st.date_input("鉴定日期", value=None)
                if st.form_submit_button("保存"):
                    if not gene.strip():
                        st.error("基因名称不能为空。")
                    else:
                        r = add_genotype(
                            mouse_id, gene.strip(), zygo,
                            test_date.isoformat() if test_date else None,
                            operator=operator_name
                        )
                        if r["success"]:
                            st.success(r["message"])
                            st.cache_data.clear()
                            st.rerun()
                        else:
                            st.error(r["message"])

        with st.expander("💀 记录死亡"):
            with st.form("form_death"):
                death_options = ["安乐死", "自然死亡", "意外死亡", "脱颈", "实验中死亡", "其他（自填）"]
                death_sel = st.selectbox("死亡方式", death_options)
                death_custom = ""
                if death_sel == "其他（自填）":
                    death_custom = st.text_input("请填写死亡方式", placeholder="如：手术并发症")
                purpose = st.text_input("目的/原因（可选）")
                ddate = st.date_input("日期", value=date.today())
                if st.form_submit_button("确认归档", type="primary"):
                    final_method = death_custom.strip() if death_sel == "其他（自填）" else death_sel
                    if death_sel == "其他（自填）" and not death_custom.strip():
                        st.error("请填写死亡方式。")
                    else:
                        r = log_death(
                            mouse_id, final_method, purpose,
                            date=ddate.isoformat() if ddate else None,
                            operator=operator_name
                        )
                        if r["success"]:
                            st.success(r["message"])
                            st.cache_data.clear()
                            st.rerun()
                        else:
                            st.error(r["message"])

        with st.expander("🏷️ 管理标签/编号"):
            # Show existing labels
            if labels:
                for lbl in labels:
                    cols = st.columns([3, 1])
                    cols[0].write(f"{lbl['label_type']}: **{lbl['label_value']}** ({lbl.get('date_applied', '—')})")
                    if cols[1].button("🗑️", key=f"del_lbl_{lbl['id']}"):
                        r = delete_label(lbl["id"])
                        if r["success"]:
                            st.success(r["message"])
                            st.rerun()
                        else:
                            st.error(r["message"])
            else:
                st.caption("暂无标签。")

            st.markdown("**添加新标签**")
            with st.form("form_add_label_profile"):
                lbl_type = st.selectbox("标签类型", LABEL_TYPES)
                lbl_value = st.text_input("编号/值", placeholder="如 L02（耳号）")
                lbl_date = st.date_input("施标日期", value=date.today())
                if st.form_submit_button("添加"):
                    if not lbl_value.strip():
                        st.error("编号不能为空。")
                    else:
                        r = add_label(mouse_id, lbl_type, lbl_value.strip(),
                                      lbl_date.isoformat(), operator_name)
                        if r["success"]:
                            st.success(r["message"])
                            st.rerun()
                        else:
                            st.error(r["message"])

        with st.expander("🔪 前往手术登记"):
            st.info("请使用侧边导航前往「🔪 手术管理」页面登记手术。")

        with st.expander("💉 前往处置登记"):
            st.info("请使用侧边导航前往「💉 处置登记」页面记录日常操作。")
