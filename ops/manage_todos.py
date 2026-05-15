import sqlite3
import os
import json
from datetime import datetime, date, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def add_todo(title: str, due_date: str = None, linked_mice: list = None,
             exp_id: str = None, created_by: str = None) -> dict:
    title = title.strip()
    if not title:
        return {"success": False, "message": "待办标题不能为空。"}
    if len(title) > 200:
        return {"success": False, "message": "标题过长（最多 200 字）。"}

    linked_mice = linked_mice or []
    if len(linked_mice) > 32:
        return {"success": False, "message": "关联小鼠最多 32 只。"}

    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO todo_items(title, due_date, linked_mice, exp_id, created_at, created_by) "
            "VALUES(?,?,?,?,?,?)",
            (title, due_date, json.dumps(linked_mice, ensure_ascii=False),
             exp_id, datetime.now().isoformat(), created_by)
        )
        new_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return {"success": True, "id": new_id, "message": f"已创建待办：{title}"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def get_active_todos(today: str = None) -> list:
    """
    Return todos that are: not done, not dismissed, and not currently snoozed.
    Sorted by due_date asc (overdue first), then by id.
    """
    if today is None:
        today = date.today().isoformat()
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM todo_items
            WHERE done = 0
              AND dismissed_at IS NULL
              AND (snoozed_until IS NULL OR snoozed_until < ?)
            ORDER BY
              CASE WHEN due_date IS NULL THEN 1 ELSE 0 END,
              due_date ASC,
              id ASC
        """, (today,))
        rows = [_parse_todo(dict(r)) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


def get_all_todos(include_dismissed: bool = False) -> list:
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        if include_dismissed:
            cursor.execute("SELECT * FROM todo_items ORDER BY created_at DESC")
        else:
            cursor.execute(
                "SELECT * FROM todo_items WHERE dismissed_at IS NULL "
                "ORDER BY done ASC, due_date ASC, created_at DESC"
            )
        rows = [_parse_todo(dict(r)) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


def complete_todo(todo_id: int) -> dict:
    return _update_todo(todo_id, done=1)


def snooze_todo(todo_id: int, snooze_days: int = 5) -> dict:
    snooze_days = max(1, min(snooze_days, 365))
    until = (date.today() + timedelta(days=snooze_days)).isoformat()
    return _update_todo(todo_id, snoozed_until=until)


def unsnooze_todo(todo_id: int) -> dict:
    """Clear the snooze so the todo becomes active immediately."""
    return _update_todo(todo_id, snoozed_until=None)


def dismiss_todo(todo_id: int) -> dict:
    return _update_todo(todo_id, dismissed_at=datetime.now().isoformat())


def delete_todo(todo_id: int) -> dict:
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM todo_items WHERE id = ?", (todo_id,))
        if cursor.rowcount == 0:
            conn.close()
            return {"success": False, "message": "未找到该待办。"}
        conn.commit()
        conn.close()
        return {"success": True, "message": "待办已删除。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def _update_todo(todo_id: int, **kwargs) -> dict:
    if not kwargs:
        return {"success": False, "message": "无更新内容。"}
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [todo_id]
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(f"UPDATE todo_items SET {sets} WHERE id = ?", vals)
        if cursor.rowcount == 0:
            conn.close()
            return {"success": False, "message": "未找到该待办。"}
        conn.commit()
        conn.close()
        return {"success": True, "message": "待办已更新。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def _parse_todo(row: dict) -> dict:
    try:
        row["linked_mice"] = json.loads(row.get("linked_mice") or "[]")
    except (json.JSONDecodeError, TypeError):
        row["linked_mice"] = []
    return row


def count_active_todos() -> int:
    try:
        today = date.today().isoformat()
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT COUNT(*) FROM todo_items
            WHERE done = 0 AND dismissed_at IS NULL
              AND (snoozed_until IS NULL OR snoozed_until < ?)
        """, (today,))
        n = cursor.fetchone()[0]
        conn.close()
        return n
    except Exception:
        return 0
