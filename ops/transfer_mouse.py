import sqlite3
import os
import json
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def transfer_mouse(
    mouse_ids: list,
    to_cage: str,
    purpose: str = "",
    date: str = None,
    operator: str = None
) -> dict:
    """
    批量转移小鼠到新笼位，同时写入每只鼠的编年史。
    全程事务保护：任一只转移失败则全部回滚。
    """
    if not mouse_ids:
        return {"success": False, "message": "转移失败：未提供任何小鼠 ID。"}

    to_cage = to_cage.upper().strip()
    mouse_ids = [mid.upper().strip() for mid in mouse_ids if mid and mid.strip()]
    if not mouse_ids:
        return {"success": False, "message": "转移失败：小鼠 ID 列表无效。"}

    if date is None:
        date = datetime.now().strftime('%Y-%m-%d')

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")

        # Detect optional columns
        cursor.execute("PRAGMA table_info(mice)")
        mice_cols = [c[1] for c in cursor.fetchall()]
        has_status = 'status' in mice_cols
        has_mice_deleted_at = 'deleted_at' in mice_cols

        cursor.execute("PRAGMA table_info(cages)")
        cage_cols = {c[1] for c in cursor.fetchall()}
        has_cage_deleted_at = 'deleted_at' in cage_cols

        cursor.execute("PRAGMA table_info(events)")
        event_cols = {r[1] for r in cursor.fetchall()}
        has_operator_col = 'operator' in event_cols

        # Verify target cage exists and is not soft-deleted
        if has_cage_deleted_at:
            cursor.execute(
                "SELECT cage_id, deleted_at FROM cages WHERE cage_id = ?", (to_cage,)
            )
            cage_row = cursor.fetchone()
            if not cage_row:
                return {"success": False,
                        "message": f"转移失败：目标笼位 '{to_cage}' 不存在，请先建立笼位。"}
            if cage_row[1]:
                return {"success": False,
                        "message": f"转移失败：目标笼位 '{to_cage}' 已被删除，无法转入小鼠。"}
        else:
            cursor.execute("SELECT cage_id FROM cages WHERE cage_id = ?", (to_cage,))
            if not cursor.fetchone():
                return {"success": False,
                        "message": f"转移失败：目标笼位 '{to_cage}' 不存在，请先建立笼位。"}

        cursor.execute("BEGIN TRANSACTION;")

        transferred = []
        for mouse_id in mouse_ids:
            if has_status:
                cursor.execute(
                    "SELECT current_cage, status FROM mice WHERE mouse_id = ?", (mouse_id,)
                )
            else:
                cursor.execute(
                    "SELECT current_cage FROM mice WHERE mouse_id = ?", (mouse_id,)
                )
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"查无此鼠：{mouse_id}")

            if has_mice_deleted_at:
                cursor.execute(
                    "SELECT deleted_at FROM mice WHERE mouse_id = ?", (mouse_id,)
                )
                del_row = cursor.fetchone()
                if del_row and del_row[0]:
                    raise ValueError(f"小鼠 {mouse_id} 已在回收站中，无法转移。")

            if has_status and row[1] == 'Dead':
                raise ValueError(f"小鼠 {mouse_id} 已死亡，无法转移。")

            from_cage = row[0] if row[0] else "未分配"

            cursor.execute(
                "UPDATE mice SET current_cage = ? WHERE mouse_id = ?", (to_cage, mouse_id)
            )

            details_json = json.dumps(
                {"转出笼": from_cage, "转入笼": to_cage, "目的": purpose},
                ensure_ascii=False
            )

            if has_operator_col:
                cursor.execute(
                    "INSERT INTO events (mouse_id, date, event_category, details, operator) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (mouse_id, date, "转移", details_json, operator)
                )
            else:
                cursor.execute(
                    "INSERT INTO events (mouse_id, date, event_category, details) "
                    "VALUES (?, ?, ?, ?)",
                    (mouse_id, date, "转移", details_json)
                )
            transferred.append({"mouse_id": mouse_id, "from": from_cage, "to": to_cage})

        conn.commit()
        return {
            "success": True,
            "transferred": transferred,
            "message": f"成功转移 {len(transferred)} 只小鼠至笼位 [{to_cage}]。"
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
