import sqlite3
import os
import json
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def log_experiment(
    exp_type: str,
    mice_roles: list,
    exp_details: dict = None,
    date: str = None,
    operator: str = None
) -> dict:
    """
    记录一次实验，并将多只小鼠关联到该实验中。

    参数:
    - exp_type: 实验大类，如 "社交行为测试", "钙成像"
    - mice_roles: 包含字典的列表，例如:
                  [{"mouse_id": "YTAA-1", "role": "Subject"},
                   {"mouse_id": "YTBB-2", "role": "Partner"}]
    - exp_details: 包含硬件/环境等弹性参数的字典，将转为 JSON
    - date: 实验日期，默认今天
    - operator: 操作人显示名
    """
    exp_type = exp_type.strip()

    now = datetime.now()
    if date is None:
        date = now.strftime('%Y-%m-%d')
    exp_id = f"EXP-{now.strftime('%Y%m%d-%H%M%S')}"

    if exp_details is None:
        exp_details = {}

    try:
        details_json = json.dumps(exp_details, ensure_ascii=False)
    except TypeError:
        return {"success": False, "message": "录入失败：提供的实验细节无法转换为 JSON 格式。"}

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")

        # Detect optional columns before opening transaction
        cursor.execute("PRAGMA table_info(experiments)")
        exp_cols = {col[1] for col in cursor.fetchall()}
        has_operator_col = 'operator' in exp_cols

        cursor.execute("PRAGMA table_info(mice)")
        mice_cols = {col[1] for col in cursor.fetchall()}
        has_deleted_at = 'deleted_at' in mice_cols

        cursor.execute("BEGIN TRANSACTION;")

        if has_operator_col:
            cursor.execute(
                "INSERT INTO experiments (exp_id, exp_type, date, details, operator) "
                "VALUES (?, ?, ?, ?, ?)",
                (exp_id, exp_type, date, details_json, operator)
            )
        else:
            cursor.execute(
                "INSERT INTO experiments (exp_id, exp_type, date, details) "
                "VALUES (?, ?, ?, ?)",
                (exp_id, exp_type, date, details_json)
            )

        for participant in mice_roles:
            mouse_id = participant.get("mouse_id", "").upper().strip()
            role = participant.get("role")
            if role:
                role = role.strip()
            else:
                role = None

            if not mouse_id:
                raise ValueError("提供的名单中存在空的小鼠 ID")

            # Reject soft-deleted mice
            if has_deleted_at:
                cursor.execute(
                    "SELECT deleted_at FROM mice WHERE mouse_id = ?", (mouse_id,)
                )
                del_row = cursor.fetchone()
                if del_row and del_row[0]:
                    raise ValueError(f"小鼠 {mouse_id} 已在回收站中，无法参与实验。")

            cursor.execute(
                "INSERT INTO experiment_participants (exp_id, mouse_id, role) "
                "VALUES (?, ?, ?)",
                (exp_id, mouse_id, role)
            )

        conn.commit()
        return {
            "success": True,
            "exp_id": exp_id,
            "message": f"成功记录实验 [{exp_id}]，共关联 {len(mice_roles)} 只小鼠。"
        }

    except sqlite3.IntegrityError:
        if conn:
            conn.rollback()
        return {
            "success": False,
            "message": "登记失败：名单中包含数据库不存在的小鼠！本次实验登记已全部撤销。"
        }
    except ValueError as ve:
        if conn:
            conn.rollback()
        return {"success": False, "message": f"数据格式错误: {str(ve)}"}
    except Exception as e:
        if conn:
            conn.rollback()
        return {"success": False, "message": f"发生系统错误: {str(e)}"}
    finally:
        if conn:
            conn.close()
