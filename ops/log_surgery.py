import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def log_surgery(
    mouse_id: str,
    surgery_type: str,
    date: str = None,
    implant_type: str = None,
    virus_type: str = None,
    brain_region: str = None,
    coordinates: str = None,
    target: str = None,
    volume_titer: str = None,
    operator: str = None
) -> dict:
    """
    为指定小鼠记录一次立体定位手术。
    所有非必填的手术细节参数默认为 None，在数据库中将存储为 NULL。
    """
    mouse_id = mouse_id.upper().strip()
    surgery_type = surgery_type.strip()

    if date is None:
        date = datetime.now().strftime('%Y-%m-%d')

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")

        # Reject soft-deleted mice
        cursor.execute("PRAGMA table_info(mice)")
        mice_cols = {col[1] for col in cursor.fetchall()}
        if 'deleted_at' in mice_cols:
            cursor.execute("SELECT deleted_at FROM mice WHERE mouse_id = ?", (mouse_id,))
            row = cursor.fetchone()
            if row and row[0]:
                return {"success": False,
                        "message": f"小鼠 {mouse_id} 已在回收站中，无法登记手术。"}

        # Detect operator column in surgeries
        cursor.execute("PRAGMA table_info(surgeries)")
        surgery_cols = {col[1] for col in cursor.fetchall()}

        if 'operator' in surgery_cols:
            cursor.execute('''
                INSERT INTO surgeries (
                    mouse_id, date, surgery_type, implant_type,
                    virus_type, brain_region, coordinates, target, volume_titer, operator
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                mouse_id, date, surgery_type, implant_type,
                virus_type, brain_region, coordinates, target, volume_titer, operator
            ))
        else:
            cursor.execute('''
                INSERT INTO surgeries (
                    mouse_id, date, surgery_type, implant_type,
                    virus_type, brain_region, coordinates, target, volume_titer
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                mouse_id, date, surgery_type, implant_type,
                virus_type, brain_region, coordinates, target, volume_titer
            ))

        conn.commit()
        return {
            "success": True,
            "message": f"成功为小鼠 {mouse_id} 登记手术记录: [{surgery_type}]"
        }

    except sqlite3.IntegrityError:
        return {
            "success": False,
            "message": f"登记失败：数据库中找不到小鼠编号 '{mouse_id}'，请先在主表中建档！"
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"发生系统错误: {str(e)}"
        }
    finally:
        if conn:
            conn.close()
