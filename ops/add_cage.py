import sqlite3
import os
import re
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

def add_cage(
    prefix: str, 
    number: str = "", 
    cage_type: str = "holding", 
    location: str = None, 
    setup_date: str = None
) -> dict:
    """
    在数据库中添加一个新笼子。
    prefix: 必须是两位英文字母 (如 "AB")
    number: 三位数字 (如 "001")，或者留空
    cage_type: 必须是 'experiment', 'breeding', 'holding' 之一
    """
    # 1. 严格清洗和验证输入格式
    prefix = prefix.upper().strip()
    number = str(number).strip()
    cage_type = cage_type.lower().strip()
    
    # 正则表达式检查：确保 prefix 是恰好两个字母
    if not re.match(r"^[A-Z]{2}$", prefix):
        return {"success": False, "message": "录入失败：笼子前缀必须是两位英文字母（例如 'AB'）。"}
    
    # 检查数字格式：如果有数字，必须是1到3位，我们统一补齐到3位
    if number:
        if not number.isdigit() or len(number) > 3:
            return {"success": False, "message": "录入失败：数字部分必须是 1 到 3 位的纯数字。"}
        number = number.zfill(3) # 比如输入 "1"，自动变成 "001"
        
    # 校验笼子类型
    valid_types = ['experiment', 'breeding', 'holding']
    if cage_type not in valid_types:
        return {"success": False, "message": f"录入失败：笼子类型必须是 {valid_types} 之一。"}

    # 组合出最终的 cage_id
    cage_id = f"{prefix}{number}"
    
    # 处理日期
    if setup_date is None:
        setup_date = datetime.now().strftime('%Y-%m-%d')

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # 插入数据
        cursor.execute('''
            INSERT INTO cages (cage_id, cage_type, setup_date, location)
            VALUES (?, ?, ?, ?)
        ''', (cage_id, cage_type, setup_date, location))
        
        conn.commit()
        return {
            "success": True, 
            "cage_id": cage_id,
            "message": f"成功建立新笼位: [{cage_id}] (类型: {cage_type})"
        }
        
    except sqlite3.IntegrityError:
        return {"success": False, "message": f"建立失败：笼位编号 '{cage_id}' 已存在！"}
    except Exception as e:
        return {"success": False, "message": f"发生系统错误: {str(e)}"}
    finally:
        if conn:
            conn.close()

# ==========================================
# 本地测试代码
# ==========================================
