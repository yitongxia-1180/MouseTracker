import streamlit as st
import sqlite3
import os
import sys
import json
from datetime import datetime, date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from utils.auth import require_login

st.set_page_config(page_title="统计看板", page_icon="📊", layout="wide")
require_login()

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

st.title("📊 统计看板")
st.caption("当前鼠群的关键指标与趋势图表。")


@st.cache_data(ttl=60)
def load_stats():
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        # ── Basic counts ──────────────────────────────
        c.execute("PRAGMA table_info(mice)")
        mice_cols = {r[1] for r in c.fetchall()}
        # Two flavours: bare (single-table queries) and m-prefixed (JOINs with
        # cages, where both tables have a deleted_at column).
        status_filter   = "(status = 'Alive' OR status IS NULL)"     if "status"     in mice_cols else "1=1"
        del_filter      = "AND deleted_at IS NULL"                   if "deleted_at" in mice_cols else ""
        m_status_filter = "(m.status = 'Alive' OR m.status IS NULL)" if "status"     in mice_cols else "1=1"
        m_del_filter    = "AND m.deleted_at IS NULL"                 if "deleted_at" in mice_cols else ""

        c.execute(f"SELECT COUNT(*) FROM mice WHERE {status_filter} {del_filter}")
        alive_count = c.fetchone()[0]

        c.execute(f"SELECT COUNT(*) FROM mice WHERE status = 'Dead' {del_filter}" if "status" in mice_cols
                  else "SELECT 0")
        dead_count = c.fetchone()[0]

        c.execute(f"SELECT sex, COUNT(*) FROM mice WHERE {status_filter} {del_filter} GROUP BY sex")
        sex_rows = dict(c.fetchall())

        # ── By cage type ──────────────────────────────
        c.execute("PRAGMA table_info(cages)")
        cage_cols = {r[1] for r in c.fetchall()}
        cage_del = "AND c.deleted_at IS NULL" if "deleted_at" in cage_cols else ""
        c.execute(f"""
            SELECT c.cage_type, COUNT(m.mouse_id)
            FROM cages c LEFT JOIN mice m
              ON m.current_cage = c.cage_id
              AND {m_status_filter} {m_del_filter}
            WHERE c.cage_type IS NOT NULL {cage_del}
            GROUP BY c.cage_type
        """)
        by_cage_type = dict(c.fetchall())

        # ── Monthly registration trend (last 12 months) ──
        c.execute("PRAGMA table_info(events)")
        evt_cols = {r[1] for r in c.fetchall()}
        if "created_at" in mice_cols:
            c.execute(f"""
                SELECT strftime('%Y-%m', created_at) as month, COUNT(*) as cnt
                FROM mice
                WHERE created_at IS NOT NULL {del_filter.replace('AND ', 'AND ')}
                GROUP BY month ORDER BY month DESC LIMIT 12
            """)
            monthly_reg = list(reversed(c.fetchall()))
        else:
            monthly_reg = []

        # ── Deaths last 90 days ───────────────────────
        if "status" in mice_cols and "deleted_at" in mice_cols:
            ninety = (date.today() - timedelta(days=90)).isoformat()
            c.execute("""
                SELECT strftime('%Y-%m', e.date) as month, COUNT(*) as cnt
                FROM events e
                WHERE e.event_category = '死亡归档' AND e.date >= ?
                GROUP BY month ORDER BY month
            """, (ninety,))
            monthly_deaths = list(c.fetchall())
        else:
            monthly_deaths = []

        # ── Genotype distribution ─────────────────────
        c.execute(f"""
            SELECT g.gene_name, COUNT(DISTINCT g.mouse_id) as cnt
            FROM genotypes g
            JOIN mice m ON g.mouse_id = m.mouse_id
            WHERE {m_status_filter} {m_del_filter}
            GROUP BY g.gene_name ORDER BY cnt DESC LIMIT 15
        """)
        gene_counts = list(c.fetchall())

        # ── Top 5 most active operators (last 30 days) ─
        if "operator" in evt_cols:
            thirty = (date.today() - timedelta(days=30)).isoformat()
            c.execute("""
                SELECT operator, COUNT(*) as cnt
                FROM events
                WHERE operator IS NOT NULL AND date >= ?
                GROUP BY operator ORDER BY cnt DESC LIMIT 5
            """, (thirty,))
            top_operators = list(c.fetchall())
        else:
            top_operators = []

        conn.close()
        return {
            "alive": alive_count,
            "dead": dead_count,
            "sex": sex_rows,
            "by_cage_type": by_cage_type,
            "monthly_reg": [(r[0], r[1]) for r in monthly_reg],
            "monthly_deaths": [(r[0], r[1]) for r in monthly_deaths],
            "gene_counts": [(r[0], r[1]) for r in gene_counts],
            "top_operators": [(r[0], r[1]) for r in top_operators],
        }
    except Exception as e:
        return {"error": str(e)}


stats = load_stats()

if "error" in stats:
    st.error(f"统计加载失败：{stats['error']}")
    st.stop()

# ── KPI row ───────────────────────────────────────
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("🐭 在活小鼠", stats["alive"])
c2.metric("💀 已归档死亡", stats["dead"])
c3.metric("♂ 公鼠", stats["sex"].get("公", 0))
c4.metric("♀ 母鼠", stats["sex"].get("母", 0))
c5.metric("❓ 未登性别", stats["sex"].get("未登记", 0))

st.markdown("---")

col_left, col_right = st.columns(2)

with col_left:
    # ── By cage type ─────────────────────────────
    st.subheader("🏠 各区小鼠数量")
    bt = stats["by_cage_type"]
    if bt:
        import pandas as pd
        df_ct = pd.DataFrame(
            [(k.capitalize(), v) for k, v in bt.items()],
            columns=["区域", "数量"]
        ).set_index("区域")
        st.bar_chart(df_ct)
    else:
        st.info("暂无笼位数据。")

    # ── Top operators ────────────────────────────
    st.subheader("👤 近30天操作次数 Top 5")
    ops = stats["top_operators"]
    if ops:
        import pandas as pd
        df_ops = pd.DataFrame(ops, columns=["操作人", "次数"]).set_index("操作人")
        st.bar_chart(df_ops)
    else:
        st.info("暂无操作记录。")

with col_right:
    # ── Monthly registration ─────────────────────
    st.subheader("📈 近12月登记数量")
    mr = stats["monthly_reg"]
    if mr:
        import pandas as pd
        df_mr = pd.DataFrame(mr, columns=["月份", "登记数"]).set_index("月份")
        st.line_chart(df_mr)
    else:
        st.info("暂无登记日期数据（需要 mice.created_at 字段）。")

    # ── Gene distribution ────────────────────────
    st.subheader("🧬 基因型分布（活体鼠，Top 15）")
    gc = stats["gene_counts"]
    if gc:
        import pandas as pd
        df_gc = pd.DataFrame(gc, columns=["基因", "鼠数"]).set_index("基因")
        st.bar_chart(df_gc)
    else:
        st.info("暂无基因型数据。")

    # ── Monthly deaths (last 90 days) ────────────
    st.subheader("💀 近90天死亡归档")
    md = stats["monthly_deaths"]
    if md:
        import pandas as pd
        df_md = pd.DataFrame(md, columns=["月份", "死亡数"]).set_index("月份")
        st.bar_chart(df_md)
    else:
        st.info("暂无死亡归档记录。")

if st.button("🔄 刷新数据"):
    st.cache_data.clear()
    st.rerun()
