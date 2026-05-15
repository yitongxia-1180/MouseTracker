import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def _validate_date(s: str) -> bool:
    try:
        datetime.strptime(s, '%Y-%m-%d')
        return True
    except (ValueError, TypeError):
        return False


def register_new_mouse(
    litter_id: str,
    mouse_num: int = None,
    sex: str = '未登记',
    dob: str = None,
    current_cage: str = None,
    father_id: str = None,
    mother_id: str = None,
    source: str = None,
    strain: str = None,
    operator: str = None
) -> dict:
    """
    登记新小鼠的基础信息到数据库中。
    返回一个字典，包含操作状态和提示信息。
    """
    litter_id = litter_id.upper().strip()
    if not litter_id:
        return {"success": False, "mouse_id": None, "message": "录入失败：Litter ID 不能为空。"}
    if current_cage:
        current_cage = current_cage.upper().strip() or None
    if father_id:
        father_id = father_id.upper().strip() or None
    if mother_id:
        mother_id = mother_id.upper().strip() or None

    if dob is not None and dob != "" and not _validate_date(dob):
        return {"success": False, "mouse_id": None,
                "message": f"录入失败：出生日期格式错误（应为 YYYY-MM-DD），实际：'{dob}'。"}

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        # Enforce FK: current_cage / father_id / mother_id must exist if given.
        # Note: father_id/mother_id are NOT declared FK in schema but current_cage IS implicit;
        # SQLite only enforces declared FKs, so we additionally validate referenced rows below.
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("BEGIN TRANSACTION")

        # Validate referenced cage exists (if given)
        if current_cage:
            cursor.execute("SELECT 1 FROM cages WHERE cage_id = ?", (current_cage,))
            if not cursor.fetchone():
                conn.rollback()
                return {"success": False, "mouse_id": None,
                        "message": f"录入失败：笼位 '{current_cage}' 不存在，请先建立笼位。"}

        # Validate referenced parents exist (if given) — best-effort, soft check.
        for pid_label, pid in (("父亲", father_id), ("母亲", mother_id)):
            if pid:
                cursor.execute("SELECT 1 FROM mice WHERE mouse_id = ?", (pid,))
                if not cursor.fetchone():
                    conn.rollback()
                    return {"success": False, "mouse_id": None,
                            "message": f"录入失败：{pid_label} ID '{pid}' 在小鼠库中不存在。"}

        if mouse_num is None:
            cursor.execute("SELECT MAX(mouse_num) FROM mice WHERE litter_id = ?", (litter_id,))
            result = cursor.fetchone()
            mouse_num = (result[0] + 1) if result[0] is not None else 1

        mouse_id = f"{litter_id}-{mouse_num}"

        cursor.execute('''
            INSERT INTO mice (
                mouse_id, litter_id, mouse_num, sex, dob, current_cage,
                father_id, mother_id, source, strain
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            mouse_id, litter_id, mouse_num, sex, dob, current_cage,
            father_id, mother_id, source, strain
        ))

        # Ensure a litter record exists for this litter_id
        now = datetime.now().isoformat()
        cursor.execute(
            "INSERT OR IGNORE INTO litters(litter_id, cage_id, dob, breeding_status, created_at, created_by) "
            "VALUES(?,?,?,?,?,?)",
            (litter_id, current_cage, dob, "合笼", now, operator)
        )

        conn.commit()
        return {"success": True, "mouse_id": mouse_id, "message": f"成功登记小鼠: {mouse_id}"}

    except sqlite3.IntegrityError:
        if conn:
            conn.rollback()
        return {"success": False, "mouse_id": None,
                "message": f"录入失败：小鼠编号 {litter_id}-{mouse_num} 已存在数据库中！"}
    except Exception as e:
        if conn:
            conn.rollback()
        return {"success": False, "mouse_id": None, "message": f"发生系统错误: {str(e)}"}
    finally:
        if conn:
            conn.close()

# ==========================================
# 简单的本地测试代码 (只有直接运行这个文件时才会执行)
# ==========================================
