import sqlite3
import os
import json
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def log_death(
    mouse_id: str,
    death_method: str,
    purpose: str = "",
    date: str = None,
    operator: str = None
) -> dict:
    """
    记录小鼠死亡归档。
    会自动将其状态改为 Dead，清空当前笼位，并记录详细事件。
    """
    mouse_id = mouse_id.upper().strip()
    if date is None:
        date = datetime.now().strftime('%Y-%m-%d')

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")

        # Ensure status column exists; detect optional columns
        cursor.execute("PRAGMA table_info(mice)")
        mice_columns = [col[1] for col in cursor.fetchall()]
        if 'status' not in mice_columns:
            cursor.execute("ALTER TABLE mice ADD COLUMN status TEXT DEFAULT 'Alive'")
            mice_columns.append('status')
        has_deleted_at = 'deleted_at' in mice_columns

        # Detect operator column in events
        cursor.execute("PRAGMA table_info(events)")
        event_cols = {r[1] for r in cursor.fetchall()}
        has_operator_col = 'operator' in event_cols

        cursor.execute("BEGIN TRANSACTION;")

        # Fetch mouse; check existence, soft-delete state, and alive status
        if has_deleted_at:
            cursor.execute(
                "SELECT status, current_cage, deleted_at FROM mice WHERE mouse_id = ?",
                (mouse_id,)
            )
            result = cursor.fetchone()
            if not result:
                raise ValueError(f"查无此鼠：{mouse_id}")
            if result[2]:
                raise ValueError(f"小鼠 {mouse_id} 已在回收站中，无法操作。")
            if result[0] == 'Dead':
                raise ValueError(f"老鼠 {mouse_id} 已经被标记为死亡，无需重复归档。")
            old_cage = result[1] if result[1] else "未知笼位"
        else:
            cursor.execute(
                "SELECT status, current_cage FROM mice WHERE mouse_id = ?", (mouse_id,)
            )
            result = cursor.fetchone()
            if not result:
                raise ValueError(f"查无此鼠：{mouse_id}")
            if result[0] == 'Dead':
                raise ValueError(f"老鼠 {mouse_id} 已经被标记为死亡，无需重复归档。")
            old_cage = result[1] if result[1] else "未知笼位"

        cursor.execute(
            "UPDATE mice SET status = 'Dead', current_cage = NULL WHERE mouse_id = ?",
            (mouse_id,)
        )

        event_details = {
            "死亡方式": death_method,
            "目的/原因": purpose,
            "最后所在笼位": old_cage
        }
        details_json = json.dumps(event_details, ensure_ascii=False)

        if has_operator_col:
            cursor.execute(
                "INSERT INTO events (mouse_id, date, event_category, details, operator) "
                "VALUES (?, ?, ?, ?, ?)",
                (mouse_id, date, '死亡归档', details_json, operator)
            )
        else:
            cursor.execute(
                "INSERT INTO events (mouse_id, date, event_category, details) "
                "VALUES (?, ?, ?, ?)",
                (mouse_id, date, '死亡归档', details_json)
            )

        conn.commit()
        return {
            "success": True,
            "message": f"成功归档：小鼠 {mouse_id} 已确认死亡，记录完毕并已移出笼位 {old_cage}。"
        }

    except ValueError as ve:
        if conn:
            conn.rollback()
        return {"success": False, "message": str(ve)}
    except Exception as e:
        if conn:
            conn.rollback()
        return {"success": False, "message": f"系统错误: {str(e)}"}
    finally:
        if conn:
            conn.close()
