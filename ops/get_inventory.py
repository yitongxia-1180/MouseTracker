import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def calculate_age(dob_str):
    if not dob_str:
        return "未知"
    try:
        dob = datetime.strptime(dob_str, '%Y-%m-%d')
        days_alive = (datetime.now() - dob).days
        if days_alive < 0:
            return "日期错误"
        weeks = days_alive // 7
        days = days_alive % 7
        return f"{weeks}周 {days}天"
    except ValueError:
        return "日期格式错误"


def dict_factory(cursor, row):
    d = {}
    for idx, col in enumerate(cursor.description):
        d[col[0]] = row[idx]
    return d


def get_inventory() -> dict:
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # ── Detect optional columns (backward-compatible) ──────────────
        cursor.execute("PRAGMA table_info(mice)")
        mice_cols = {col[1] for col in cursor.fetchall()}
        status_check = "(m.status = 'Alive' OR m.status IS NULL)" if 'status' in mice_cols else "1=1"
        deleted_check = "AND m.deleted_at IS NULL" if 'deleted_at' in mice_cols else ""

        cursor.execute("PRAGMA table_info(cages)")
        cage_cols = {col[1] for col in cursor.fetchall()}
        cage_deleted_check = "AND c.deleted_at IS NULL" if 'deleted_at' in cage_cols else ""

        # Check if mouse_labels table exists for ⚠️ indicator
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='mouse_labels'")
        has_labels_table = cursor.fetchone() is not None

        # Switch to dict_factory for main query
        conn.row_factory = dict_factory
        cursor = conn.cursor()

        if 'deleted_at' in cage_cols:
            cage_join = "LEFT JOIN cages c ON m.current_cage = c.cage_id AND c.deleted_at IS NULL"
        else:
            cage_join = "LEFT JOIN cages c ON m.current_cage = c.cage_id"

        query = f'''
            SELECT
                c.cage_type,
                c.cage_id,
                m.mouse_id,
                m.dob,
                m.sex,
                GROUP_CONCAT(
                    g.gene_name || ' (' || COALESCE(g.zygosity, '未知') || ')', ', '
                ) as genotypes
            FROM mice m
            {cage_join}
            LEFT JOIN genotypes g ON m.mouse_id = g.mouse_id
            WHERE {status_check} {deleted_check}
            GROUP BY m.mouse_id
            ORDER BY c.cage_type, c.cage_id, m.mouse_num
        '''
        cursor.execute(query)
        raw_data = cursor.fetchall()

        # Build set of mice with at least one ear-tag label (for ⚠️ indicator)
        labeled_mice = set()
        if has_labels_table:
            # Use non-dict cursor for this simple query
            conn2 = sqlite3.connect(DB_PATH)
            c2 = conn2.cursor()
            c2.execute("SELECT DISTINCT mouse_id FROM mouse_labels WHERE label_type = '耳标'")
            labeled_mice = {r[0] for r in c2.fetchall()}
            conn2.close()

        inventory = {}
        for row in raw_data:
            c_type = row['cage_type'].capitalize() if row['cage_type'] else "未分配"
            c_id = row['cage_id'] if row['cage_id'] else "游离（无笼号）"

            if c_type not in inventory:
                inventory[c_type] = {}
            if c_id not in inventory[c_type]:
                inventory[c_type][c_id] = []

            mouse_entry = {
                "ID": row['mouse_id'],
                "性别": row['sex'],
                "年龄": calculate_age(row['dob']),
                "基因型": row['genotypes'] if row['genotypes'] else "WT / 未鉴定",
            }
            if has_labels_table:
                mouse_entry["无标签"] = row['mouse_id'] not in labeled_mice

            inventory[c_type][c_id].append(mouse_entry)

        return {"success": True, "data": inventory}

    except Exception as e:
        return {"success": False, "message": f"查询系统错误: {str(e)}"}
    finally:
        if conn:
            conn.close()
