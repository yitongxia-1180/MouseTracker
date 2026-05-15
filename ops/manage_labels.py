import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

LABEL_TYPES = ["耳标", "脚趾剪", "纹身", "颈圈", "芯片", "其他"]


def add_label(mouse_id: str, label_type: str, label_value: str,
              date_applied: str = None, operator: str = None) -> dict:
    mouse_id = mouse_id.upper().strip()
    label_value = label_value.strip()
    label_type = label_type.strip()

    if not mouse_id:
        return {"success": False, "message": "鼠号不能为空。"}
    if not label_type:
        return {"success": False, "message": "标签类型不能为空。"}
    if not label_value:
        return {"success": False, "message": "标签值不能为空。"}

    if date_applied is None:
        date_applied = datetime.now().strftime('%Y-%m-%d')

    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")

        # Verify mouse exists
        cursor.execute("SELECT mouse_id FROM mice WHERE mouse_id = ?", (mouse_id,))
        if not cursor.fetchone():
            conn.close()
            return {"success": False, "message": f"找不到小鼠：{mouse_id}"}

        cursor.execute(
            "INSERT INTO mouse_labels(mouse_id, label_type, label_value, date_applied, operator) "
            "VALUES(?,?,?,?,?)",
            (mouse_id, label_type, label_value, date_applied, operator)
        )
        conn.commit()
        conn.close()
        return {"success": True, "message": f"已为 {mouse_id} 添加 {label_type}：{label_value}"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def get_labels(mouse_id: str) -> list:
    """Return all labels for a mouse, ordered by date desc."""
    mouse_id = mouse_id.upper().strip()
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, label_type, label_value, date_applied, operator "
            "FROM mouse_labels WHERE mouse_id = ? ORDER BY date_applied DESC, id DESC",
            (mouse_id,)
        )
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


def delete_label(label_id: int) -> dict:
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM mouse_labels WHERE id = ?", (label_id,))
        if cursor.rowcount == 0:
            conn.close()
            return {"success": False, "message": "未找到该标签记录。"}
        conn.commit()
        conn.close()
        return {"success": True, "message": "标签已删除。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def get_mice_missing_ear_tag() -> list:
    """Return mouse_ids of alive mice that have no 耳标 label."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(mice)")
        cols = {r[1] for r in cursor.fetchall()}
        status_filter = "(m.status = 'Alive' OR m.status IS NULL)" if 'status' in cols else "1=1"
        deleted_filter = "AND m.deleted_at IS NULL" if 'deleted_at' in cols else ""
        cursor.execute(f"""
            SELECT m.mouse_id FROM mice m
            WHERE {status_filter} {deleted_filter}
              AND m.current_cage IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM mouse_labels ml
                  WHERE ml.mouse_id = m.mouse_id AND ml.label_type = '耳标'
              )
        """)
        rows = [r[0] for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


def get_label_summary_for_mice(mouse_ids: list) -> dict:
    """
    Return dict {mouse_id: list_of_label_strings} for a batch of mice.
    Efficient single query.
    """
    if not mouse_ids:
        return {}
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        placeholders = ",".join("?" * len(mouse_ids))
        cursor.execute(
            f"SELECT mouse_id, label_type, label_value FROM mouse_labels "
            f"WHERE mouse_id IN ({placeholders}) ORDER BY mouse_id, date_applied",
            mouse_ids
        )
        result = {}
        for mid, ltype, lval in cursor.fetchall():
            result.setdefault(mid, []).append(f"{ltype}:{lval}")
        conn.close()
        return result
    except Exception:
        return {}
