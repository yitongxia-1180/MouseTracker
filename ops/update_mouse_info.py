import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

def update_mouse_info(
    mouse_id: str,
    sex: str = None,
    dob: str = None,
    father_id: str = None,
    mother_id: str = None,
    source: str = None,
    strain: str = None,
    current_cage: str = None,
    caller_role: str = None
) -> dict:
    """
    修改或补充已存在小鼠的基础信息。
    注意：修改 current_cage 不会生成历史转移记录，仅用于纠正录入错误。
    正常的移笼操作请务必使用 transfer_mouse.py！
    """
    mouse_id = mouse_id.upper().strip()
    
    update_fields = {}
    if sex is not None: update_fields['sex'] = sex
    if dob is not None: update_fields['dob'] = dob
    if father_id is not None: update_fields['father_id'] = father_id
    if mother_id is not None: update_fields['mother_id'] = mother_id
    if source is not None: update_fields['source'] = source
    if strain is not None: update_fields['strain'] = strain
    
    # 【新增】处理笼位纠错
    if current_cage is not None: 
        # 如果传入的是空字符串，我们把它转换为 NULL (表示这只鼠暂时没有笼子)
        if current_cage.strip() == "":
            update_fields['current_cage'] = None
        else:
            update_fields['current_cage'] = current_cage.upper().strip()
    
    if not update_fields:
        return {"success": False, "message": "未提供任何需要更新的信息。"}

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # 开启外键约束，防止纠错时把笼号改成了不存在的笼子
        cursor.execute("PRAGMA foreign_keys = ON;")
        
        # Check soft-delete: only super_admin can edit soft-deleted mice
        cursor.execute("PRAGMA table_info(mice)")
        mice_cols = {col[1] for col in cursor.fetchall()}
        if 'deleted_at' in mice_cols:
            cursor.execute(
                "SELECT mouse_id, deleted_at FROM mice WHERE mouse_id = ?", (mouse_id,)
            )
            row = cursor.fetchone()
            if not row:
                return {"success": False, "message": f"更新失败：数据库中不存在小鼠 {mouse_id}。"}
            if row[1] and caller_role != "super_admin":
                return {"success": False, "message": "该小鼠已在回收站中，仅超级管理员可修改。"}
        else:
            cursor.execute("SELECT mouse_id FROM mice WHERE mouse_id = ?", (mouse_id,))
            if not cursor.fetchone():
                return {"success": False, "message": f"更新失败：数据库中不存在小鼠 {mouse_id}。"}

        set_clause = ", ".join([f"{key} = ?" for key in update_fields.keys()])
        sql_query = f"UPDATE mice SET {set_clause} WHERE mouse_id = ?"
        
        values = list(update_fields.values())
        values.append(mouse_id)
        
        cursor.execute(sql_query, tuple(values))
        conn.commit()
        
        updated_keys = ", ".join(update_fields.keys())
        return {
            "success": True, 
            "message": f"成功更新小鼠 {mouse_id} 的信息: [{updated_keys}]"
        }
        
    except sqlite3.IntegrityError:
        return {"success": False, "message": "更新失败：您输入的纠错笼位在笼子数据库中不存在！"}
    except Exception as e:
        return {"success": False, "message": f"发生系统错误: {str(e)}"}
    finally:
        if conn:
            conn.close()