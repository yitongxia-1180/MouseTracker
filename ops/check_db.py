import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

def check_database_integrity(auto_fix_case=True) -> dict:
    issues_found = []
    fixes_applied = []
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        # Use plain tuples (no row_factory) to avoid sqlite3.Row key-access errors
        cursor = conn.cursor()

        uppercase_rules = {
            'cages': ['cage_id'],
            'mice': ['mouse_id', 'litter_id', 'current_cage', 'father_id', 'mother_id'],
            'genotypes': ['mouse_id'],
            'events': ['mouse_id'],
            'surgeries': ['mouse_id'],
            'experiments': ['exp_id'],
            'experiment_participants': ['exp_id', 'mouse_id']
        }

        for table, columns in uppercase_rules.items():
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
            if not cursor.fetchone():
                continue

            # Filter to only columns that actually exist in the table
            cursor.execute(f"PRAGMA table_info({table})")
            actual_cols = {row[1] for row in cursor.fetchall()}
            valid_cols = [c for c in columns if c in actual_cols]
            if not valid_cols:
                continue

            cols_str = ", ".join(valid_cols)
            cursor.execute(f"SELECT rowid, {cols_str} FROM {table}")
            rows = cursor.fetchall()

            for row in rows:
                rowid = row[0]
                for i, col in enumerate(valid_cols):
                    val = row[i + 1]
                    if val is not None and isinstance(val, str):
                        correct_val = val.upper().strip()
                        if val != correct_val:
                            issues_found.append(
                                f"表 [{table}] 字段 '{col}' 存在异常值: '{val}'"
                            )
                            if auto_fix_case:
                                try:
                                    cursor.execute(
                                        f"UPDATE {table} SET {col} = ? WHERE rowid = ?",
                                        (correct_val, rowid)
                                    )
                                    fixes_applied.append(
                                        f"已修复: '{val}' -> '{correct_val}'"
                                    )
                                except sqlite3.IntegrityError:
                                    fixes_applied.append(
                                        f"修复失败: '{correct_val}' 主键冲突，需人工介入"
                                    )

        if auto_fix_case and fixes_applied:
            conn.commit()

        has_issues = bool(issues_found)
        if not has_issues:
            status_msg = "体检完成：数据库健康，未发现大小写或空格问题！"
        else:
            status_msg = f"体检完成：发现 {len(issues_found)} 个问题。"
            if auto_fix_case:
                status_msg += " 自动修复已运行。"

        return {
            "success": True,
            "has_issues": has_issues,
            "issues": issues_found,
            "fixes": fixes_applied,
            "message": status_msg
        }

    except Exception as e:
        if conn:
            conn.rollback()
        return {
            "success": False,
            "has_issues": False,
            "issues": [],
            "fixes": [],
            "message": f"体检程序崩溃: {str(e)}"
        }
    finally:
        if conn:
            conn.close()
