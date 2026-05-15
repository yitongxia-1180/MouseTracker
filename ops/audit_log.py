"""
System-level audit logging.

Records actor + action + target for non-mouse-centric operations:
  - login_success / login_failed / login_locked / logout
  - user_create / user_approve / user_reject / user_update / password_change / password_reset
  - settings_update / breeding_stages_update
  - backup_download
  - cage_soft_delete / cage_restore / cage_purge
  - mouse_soft_delete (when added) / mouse_restore / mouse_purge

The mouse-centric `events` table is unchanged; this is a parallel trail that
cannot be rewritten by display_name changes.
"""
import sqlite3
import os
import json as _json
from datetime import datetime, date, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def write(actor: str, action: str, target: str = None,
          success: bool = True, detail=None) -> bool:
    """
    Insert one audit record. Best-effort: failure to write must NOT break the
    caller's primary action. Returns True on success.
    """
    try:
        if detail is not None and not isinstance(detail, str):
            try:
                detail = _json.dumps(detail, ensure_ascii=False)
            except Exception:
                detail = str(detail)
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT INTO audit_logs(timestamp, actor, action, target, success, detail) "
            "VALUES(?,?,?,?,?,?)",
            (datetime.now().isoformat(), actor or "", action,
             target, 1 if success else 0, detail)
        )
        conn.commit()
        conn.close()
        return True
    except Exception:
        return False


def query(date_from: str = None, date_to: str = None,
          actor: str = None, action: str = None, limit: int = 500) -> list:
    """Return audit log rows matching filters, newest first."""
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        clauses = []
        params = []
        if date_from:
            clauses.append("substr(timestamp, 1, 10) >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("substr(timestamp, 1, 10) <= ?")
            params.append(date_to)
        if actor:
            clauses.append("actor = ?")
            params.append(actor)
        if action:
            clauses.append("action LIKE ?")
            params.append(f"%{action}%")
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(max(1, min(limit, 2000)))
        c.execute(
            f"SELECT id, timestamp, actor, action, target, success, detail "
            f"FROM audit_logs{where} ORDER BY id DESC LIMIT ?",
            params
        )
        rows = [dict(r) for r in c.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []
