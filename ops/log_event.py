import sqlite3
import os
import json
from datetime import datetime

# 获取数据库文件的绝对路径
DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

def log_event(
    mouse_id: str,
    event_category: str,
    details_dict: dict,
    date: str = None,
    operator: str = None
) -> dict:
    """
    为指定小鼠记录一条日常事件。
    details_dict: 包含该事件所有具体参数的字典，将被转化为 JSON 文本存入数据库。
    """
    mouse_id = mouse_id.upper().strip()
    event_category = event_category.strip()

    # 如果没有填日期，自动获取今天的日期
    if date is None:
        date = datetime.now().strftime('%Y-%m-%d')

    # 将 Python 字典转化为 JSON 格式的字符串
    # ensure_ascii=False 确保中文字符在数据库中正常显示，而不是变成 Unicode 乱码
    try:
        details_json = json.dumps(details_dict, ensure_ascii=False)
    except TypeError:
        return {"success": False, "message": "录入失败：提供的详细信息无法被转换为 JSON 格式。"}

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # 开启外键约束，防止给不存在的老鼠记录事件
        cursor.execute("PRAGMA foreign_keys = ON;")

        # Check if events table has operator column
        cursor.execute("PRAGMA table_info(events)")
        event_cols = {r[1] for r in cursor.fetchall()}
        has_operator_col = 'operator' in event_cols

        if has_operator_col:
            cursor.execute(
                "INSERT INTO events (mouse_id, date, event_category, details, operator) "
                "VALUES (?, ?, ?, ?, ?)",
                (mouse_id, date, event_category, details_json, operator)
            )
        else:
            cursor.execute(
                "INSERT INTO events (mouse_id, date, event_category, details) "
                "VALUES (?, ?, ?, ?)",
                (mouse_id, date, event_category, details_json)
            )

        conn.commit()
        return {
            "success": True,
            "message": f"成功为小鼠 {mouse_id} 记录事件: [{event_category}]"
        }

    except sqlite3.IntegrityError:
        return {
            "success": False,
            "message": f"登记失败：数据库中找不到小鼠编号 '{mouse_id}'！"
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"发生系统错误: {str(e)}"
        }
    finally:
        if conn:
            conn.close()

# ==========================================
# 本地测试代码：展示应对不同事件的极度灵活性
# ==========================================
