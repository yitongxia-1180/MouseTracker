import streamlit as st
import sqlite3
import os
import sys
import json

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from utils.auth import require_login

st.set_page_config(page_title="全局搜索", page_icon="🌐", layout="wide")
require_login()

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

st.title("🌐 全局搜索")

# ── Search input ─────────────────────────────────
query = st.text_input(
    "搜索",
    placeholder="鼠号、笼号、备注、基因名称……",
    value=st.query_params.get("q", "")
)

if not query or not query.strip():
    st.info("请在上方输入关键词进行搜索。")
    st.stop()

q = query.strip()
st.markdown(f"**搜索：** `{q}`")
st.markdown("---")

# ── Search DB ────────────────────────────────────
def search_all(keyword: str) -> dict:
    like = f"%{keyword}%"
    results = {"mice": [], "cages": [], "events": [], "genotypes": []}
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        # mice
        c.execute("PRAGMA table_info(mice)")
        mice_cols = {r[1] for r in c.fetchall()}
        del_filter = "AND deleted_at IS NULL" if "deleted_at" in mice_cols else ""
        c.execute(f"""
            SELECT mouse_id, litter_id, sex, dob, current_cage, strain, source
            FROM mice
            WHERE (mouse_id LIKE ? OR litter_id LIKE ? OR strain LIKE ? OR source LIKE ?)
            {del_filter}
            LIMIT 50
        """, (like, like, like, like))
        results["mice"] = [dict(r) for r in c.fetchall()]

        # cages
        c.execute("PRAGMA table_info(cages)")
        cage_cols = {r[1] for r in c.fetchall()}
        cage_del = "AND deleted_at IS NULL" if "deleted_at" in cage_cols else ""
        c.execute(f"""
            SELECT cage_id, cage_type, location, setup_date
            FROM cages
            WHERE (cage_id LIKE ? OR location LIKE ?)
            {cage_del}
            LIMIT 20
        """, (like, like))
        results["cages"] = [dict(r) for r in c.fetchall()]

        # events
        c.execute("PRAGMA table_info(events)")
        evt_cols = {r[1] for r in c.fetchall()}
        op_col = ", operator" if "operator" in evt_cols else ""
        c.execute(f"""
            SELECT mouse_id, event_category, date, details {op_col}
            FROM events
            WHERE mouse_id LIKE ? OR event_category LIKE ? OR details LIKE ?
            ORDER BY date DESC LIMIT 50
        """, (like, like, like))
        results["events"] = [dict(r) for r in c.fetchall()]

        # genotypes
        c.execute("""
            SELECT g.mouse_id, g.gene_name, g.zygosity, g.test_date
            FROM genotypes g
            WHERE g.gene_name LIKE ?
            ORDER BY g.test_date DESC LIMIT 30
        """, (like,))
        results["genotypes"] = [dict(r) for r in c.fetchall()]

        conn.close()
    except Exception as e:
        st.error(f"搜索出错：{e}")
    return results


def fmt_details(d):
    if not d:
        return ""
    try:
        obj = json.loads(d)
        return "  ·  ".join(f"{k}: {v}" for k, v in obj.items())
    except Exception:
        return str(d)


with st.spinner("搜索中…"):
    res = search_all(q)

total = sum(len(v) for v in res.values())
st.caption(f"共找到 {total} 条结果")

# ── Results ──────────────────────────────────────
import pandas as pd

if res["mice"]:
    st.subheader(f"🐭 小鼠 ({len(res['mice'])})")
    df_mice = pd.DataFrame(res["mice"])
    col_map = {"mouse_id": "鼠号", "litter_id": "Litter", "sex": "性别",
               "dob": "出生日期", "current_cage": "当前笼位", "strain": "品系", "source": "来源"}
    df_mice = df_mice.rename(columns=col_map)
    st.dataframe(df_mice, use_container_width=True, hide_index=True)

    st.caption("点击「📖 小鼠档案」页面可查看详细档案。")

if res["cages"]:
    st.subheader(f"🏠 笼位 ({len(res['cages'])})")
    df_cages = pd.DataFrame(res["cages"])
    col_map = {"cage_id": "笼号", "cage_type": "类型", "location": "位置", "setup_date": "建立日期"}
    df_cages = df_cages.rename(columns=col_map)
    st.dataframe(df_cages, use_container_width=True, hide_index=True)

if res["events"]:
    st.subheader(f"📅 事件记录 ({len(res['events'])})")
    df_evts = pd.DataFrame(res["events"])
    if "details" in df_evts.columns:
        df_evts["details"] = df_evts["details"].apply(fmt_details)
    col_map = {"mouse_id": "鼠号", "event_category": "类型", "date": "日期",
               "details": "详情", "operator": "操作人"}
    df_evts = df_evts.rename(columns={k: v for k, v in col_map.items() if k in df_evts.columns})
    st.dataframe(df_evts, use_container_width=True, hide_index=True)

if res["genotypes"]:
    st.subheader(f"🧬 基因型 ({len(res['genotypes'])})")
    df_geno = pd.DataFrame(res["genotypes"])
    col_map = {"mouse_id": "鼠号", "gene_name": "基因", "zygosity": "合子型", "test_date": "鉴定日期"}
    df_geno = df_geno.rename(columns=col_map)
    st.dataframe(df_geno, use_container_width=True, hide_index=True)

if total == 0:
    st.info(f"未找到包含「{q}」的记录。")
