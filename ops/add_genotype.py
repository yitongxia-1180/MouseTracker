import sqlite3
import os
from datetime import datetime

# 获取数据库文件的绝对路径
DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

def add_genotype(
    mouse_id: str,
    gene_name: str,
    zygosity: str = '未鉴定',
    test_date: str = None,
    is_inferred: int = 0,
    operator: str = None
) -> dict:
    """为指定小鼠登记或更新一条基因型记录（UPSERT）。"""
    mouse_id = mouse_id.upper().strip()
    gene_name = gene_name.strip()

    if test_date is None:
        test_date = datetime.now().strftime('%Y-%m-%d')

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("PRAGMA foreign_keys = ON;")

        # UPSERT: check if (mouse_id, gene_name) already exists
        cursor.execute(
            "SELECT id, zygosity, test_date FROM genotypes WHERE mouse_id = ? AND gene_name = ?",
            (mouse_id, gene_name)
        )
        existing = cursor.fetchone()

        if existing:
            cursor.execute(
                "UPDATE genotypes SET zygosity = ?, test_date = ?, is_inferred = ? WHERE id = ?",
                (zygosity, test_date, int(is_inferred), existing[0])
            )
            conn.commit()
            return {
                "success": True,
                "message": f"已更新小鼠 {mouse_id} 的基因型: {gene_name} ({existing[1]} → {zygosity})"
            }
        else:
            cursor.execute('''
                INSERT INTO genotypes (mouse_id, gene_name, zygosity, test_date, is_inferred)
                VALUES (?, ?, ?, ?, ?)
            ''', (mouse_id, gene_name, zygosity, test_date, int(is_inferred)))
            conn.commit()
            return {
                "success": True,
                "message": f"成功为小鼠 {mouse_id} 登记基因型: {gene_name} ({zygosity})"
            }

    except sqlite3.IntegrityError:
        return {
            "success": False,
            "message": f"登记失败：数据库中找不到小鼠编号 '{mouse_id}'，请先在主表中登记该小鼠！"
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
# 本地测试代码
# ==========================================
