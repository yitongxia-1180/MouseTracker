import sqlite3
import os
import json

# 获取数据库文件的绝对路径
DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

def dict_factory(cursor, row):
    """一个极其好用的魔法工具：把数据库返回的干瘪数据(tuple)变成带有列名的字典(dict)"""
    d = {}
    for idx, col in enumerate(cursor.description):
        d[col[0]] = row[idx]
    return d

def get_mouse_history(mouse_id: str) -> dict:
    """
    获取指定小鼠的全部编年史。
    返回格式: {"success": True, "basic_info": {...}, "timeline": [...]}
    """
    mouse_id = mouse_id.upper().strip()
    
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        # 挂载魔法工具，让查询结果直接变成字典格式
        conn.row_factory = dict_factory 
        cursor = conn.cursor()
        
        # 1. 查询基础信息
        cursor.execute("SELECT * FROM mice WHERE mouse_id = ?", (mouse_id,))
        basic_info = cursor.fetchone()
        
        if not basic_info:
            return {"success": False, "message": f"查无此鼠：数据库中找不到 {mouse_id}"}
        
        # 准备一个空列表，用来装所有的时间轴事件
        timeline = []
        
        # [放入起点] 如果有出生日期，算作第一个事件
        if basic_info['dob']:
            timeline.append({
                "date": basic_info['dob'],
                "category": "基础档案",
                "title": "出生",
                "details": {"来源": basic_info['source'], "品系": basic_info['strain']}
            })
            
        # 2. 捞取基因型鉴定记录
        cursor.execute(
            "SELECT test_date, gene_name, zygosity FROM genotypes WHERE mouse_id = ? "
            "ORDER BY test_date, id",
            (mouse_id,)
        )
        for row in cursor.fetchall():
            date = row['test_date'] if row['test_date'] else basic_info['dob'] or "未知日期"
            timeline.append({
                "date": date,
                "category": "基因型",
                "title": f"鉴定: {row['gene_name']}",
                "details": {"状态": row['zygosity']}
            })

        # 3. 捞取日常事件
        cursor.execute(
            "SELECT date, event_category, details FROM events WHERE mouse_id = ? "
            "ORDER BY date, id",
            (mouse_id,)
        )
        for row in cursor.fetchall():
            # 把数据库里的 JSON 字符串变回 Python 字典
            try:
                parsed_details = json.loads(row['details']) if row['details'] else {}
            except (json.JSONDecodeError, TypeError):
                parsed_details = {"原始记录": str(row['details'])}
            timeline.append({
                "date": row['date'],
                "category": "日常操作",
                "title": row['event_category'],
                "details": parsed_details
            })

        # 4. 捞取手术记录
        cursor.execute(
            "SELECT * FROM surgeries WHERE mouse_id = ? ORDER BY date, id",
            (mouse_id,)
        )
        for row in cursor.fetchall():
            # 过滤掉手术记录里那些为空 (NULL) 的细节，让展示更清爽
            surgery_details = {k: v for k, v in row.items() if v is not None and k not in ['id', 'mouse_id', 'date', 'surgery_type']}
            timeline.append({
                "date": row['date'],
                "category": "手术",
                "title": row['surgery_type'],
                "details": surgery_details
            })

        # 5. 捞取实验记录 (跨表联结的魔法)
        # 用 JOIN 指令把 participants 表和 experiments 表拼在一起查
        query = '''
            SELECT e.date, e.exp_id, e.exp_type, e.details, ep.role
            FROM experiment_participants ep
            JOIN experiments e ON ep.exp_id = e.exp_id
            WHERE ep.mouse_id = ?
            ORDER BY e.date, e.exp_id
        '''
        cursor.execute(query, (mouse_id,))
        for row in cursor.fetchall():
            try:
                parsed_details = json.loads(row['details']) if row['details'] else {}
            except (json.JSONDecodeError, TypeError):
                parsed_details = {"原始记录": str(row['details'])}
            # 把它在实验里的角色也加进细节里
            if row['role']:
                parsed_details['小鼠角色'] = row['role']
            parsed_details['实验编号'] = row['exp_id']
            
            timeline.append({
                "date": row['date'],
                "category": "行为/成像实验",
                "title": row['exp_type'],
                "details": parsed_details
            })

        # 终极奥义：按日期从早到晚进行排序！(完全无视你的录入时间)
        # 如果有些记录实在没有日期，默认排在最前面
        timeline.sort(key=lambda x: x['date'] if x['date'] else "0000-00-00")

        return {
            "success": True,
            "basic_info": basic_info,
            "timeline": timeline
        }
        
    except Exception as e:
        return {"success": False, "message": f"系统错误: {str(e)}"}
    finally:
        if conn:
            conn.close()

# ==========================================
# 本地测试代码：见证奇迹的时刻
# ==========================================
