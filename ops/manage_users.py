import sqlite3
import os
import hashlib
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

ROLES = ["user", "admin", "super_admin"]
ROLE_LABELS = {"user": "普通用户", "admin": "管理员", "super_admin": "超级管理员"}
_ROLE_RANK = {"user": 0, "admin": 1, "super_admin": 2}


def _can_act_on(caller_role: str, target_role: str) -> bool:
    """
    Returns True if caller is allowed to create/modify a user with target_role
    (or assign target_role to an existing user).

    Rules:
      - super_admin: can act on admin and user (NOT other super_admins)
      - admin:      can act only on user
      - user:       cannot act on anyone

    No one except the initial default admin seed can create another super_admin.
    """
    if target_role == "super_admin":
        return False  # No new super_admins allowed
    cr = _ROLE_RANK.get(caller_role, -1)
    tr = _ROLE_RANK.get(target_role, -1)
    if cr < 1 or tr < 0:
        return False
    return tr < cr


def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


# ── Login lockout policy ────────────────────────────────────────────────────
LOCKOUT_THRESHOLD = 5      # consecutive failures before locking
LOCKOUT_SECONDS   = 60     # how long the account stays locked
COOLDOWN_SECONDS  = 2      # min spacing between attempts


def _now_iso():
    from datetime import datetime
    return datetime.now().isoformat()


def get_login_state(username: str) -> dict:
    """
    Return current lockout state for a username (does not require existence).
    Keys: exists, fail_count, lock_until (ISO|None), last_attempt_at, is_locked,
          seconds_remaining
    """
    from datetime import datetime
    state = {
        "exists": False, "fail_count": 0, "lock_until": None,
        "last_attempt_at": None, "is_locked": False, "seconds_remaining": 0,
    }
    if not username:
        return state
    username = username.strip().lower()
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(
            "SELECT fail_count, lock_until, last_attempt_at "
            "FROM users WHERE username = ?", (username,)
        )
        row = cur.fetchone()
        conn.close()
        if not row:
            return state
        state["exists"] = True
        state["fail_count"] = row["fail_count"] or 0
        state["lock_until"] = row["lock_until"]
        state["last_attempt_at"] = row["last_attempt_at"]
        if row["lock_until"]:
            try:
                lock_dt = datetime.fromisoformat(row["lock_until"])
                remaining = (lock_dt - datetime.now()).total_seconds()
                if remaining > 0:
                    state["is_locked"] = True
                    state["seconds_remaining"] = int(remaining) + 1
            except (ValueError, TypeError):
                pass
        return state
    except Exception:
        return state


def _record_failed_attempt(username: str) -> dict:
    """Increment fail_count for username; lock if threshold hit. Returns updated state."""
    from datetime import datetime, timedelta
    username = username.strip().lower()
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute("SELECT fail_count FROM users WHERE username = ?", (username,))
        row = cur.fetchone()
        if not row:
            # Unknown username — don't create rows from failed attempts.
            conn.close()
            return {"locked": False}
        new_fc = (row[0] or 0) + 1
        lock_until = None
        if new_fc >= LOCKOUT_THRESHOLD:
            lock_until = (datetime.now() + timedelta(seconds=LOCKOUT_SECONDS)).isoformat()
        cur.execute(
            "UPDATE users SET fail_count = ?, lock_until = ?, last_attempt_at = ? "
            "WHERE username = ?",
            (new_fc, lock_until, _now_iso(), username)
        )
        conn.commit()
        conn.close()
        return {"locked": lock_until is not None, "fail_count": new_fc, "lock_until": lock_until}
    except Exception:
        return {"locked": False}


def _record_successful_login(username: str) -> None:
    """Reset fail_count, clear lock, stamp last_login_at."""
    username = username.strip().lower()
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "UPDATE users SET fail_count = 0, lock_until = NULL, "
            "last_login_at = ?, last_attempt_at = ? WHERE username = ?",
            (_now_iso(), _now_iso(), username)
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


def admin_unlock_user(username: str, caller_role: str = None,
                      caller_actor: str = None) -> dict:
    """Allow admin/super_admin to clear a user's lockout state."""
    username = username.strip().lower()
    if caller_role is not None:
        target = get_user(username)
        if target and not _can_act_on(caller_role, target.get("role", "user")):
            return {"success": False, "message": "权限不足：无法解锁该用户。"}
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET fail_count = 0, lock_until = NULL WHERE username = ?",
            (username,)
        )
        if cur.rowcount == 0:
            conn.close()
            return {"success": False, "message": "未找到该用户。"}
        conn.commit()
        conn.close()
        _audit(caller_actor, "user_unlock", target=username)
        return {"success": True, "message": f"用户 {username} 已解锁。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def verify_user(username: str, password: str):
    """
    Returns user dict on success, None on failure.

    Side effects: updates fail_count / lock_until / last_login_at on the row.
    Callers should check `get_login_state(username)` BEFORE calling this to
    show a lock message; this function will still refuse a locked account.
    """
    if not username or not password:
        return None
    username = username.strip().lower()

    # Refuse if locked
    state = get_login_state(username)
    if state["is_locked"]:
        return None

    pw_hash = _hash_password(password)
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, username, role, display_name, group_name, active "
            "FROM users WHERE username = ? AND password_hash = ? AND active = 1",
            (username, pw_hash)
        )
        row = cursor.fetchone()
        conn.close()
        if row:
            _record_successful_login(username)
            return dict(row)
        # Wrong password or inactive
        _record_failed_attempt(username)
        return None
    except Exception:
        return None


def _audit(actor, action, target=None, success=True, detail=None):
    """Best-effort audit; never raises."""
    try:
        from ops import audit_log
        audit_log.write(actor or "", action, target=target, success=success, detail=detail)
    except Exception:
        pass


def create_user(username: str, password: str, role: str = "user",
                display_name: str = "", group_name: str = "",
                caller_role: str = None, caller_actor: str = None) -> dict:
    username = username.strip().lower()
    if not username:
        return {"success": False, "message": "用户名不能为空。"}
    if len(username) < 2 or len(username) > 32:
        return {"success": False, "message": "用户名长度须在 2–32 字符之间。"}
    if not username.replace("_", "").replace("-", "").isalnum():
        return {"success": False, "message": "用户名只能含字母、数字、下划线或连字符。"}
    if not password or len(password) < 6:
        return {"success": False, "message": "密码至少 6 位。"}
    if role not in ROLES:
        return {"success": False, "message": f"非法角色，允许值：{', '.join(ROLES)}"}

    if caller_role is not None and not _can_act_on(caller_role, role):
        return {"success": False,
                "message": f"权限不足：无法创建「{ROLE_LABELS.get(role, role)}」级别账号。"}

    display_name = (display_name or username).strip()
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        # Enforce display_name uniqueness at app layer
        if display_name:
            cursor.execute(
                "SELECT 1 FROM users WHERE display_name = ?", (display_name,)
            )
            if cursor.fetchone():
                conn.close()
                return {"success": False, "message": f"显示名称 '{display_name}' 已被其他用户使用。"}
        cursor.execute(
            "INSERT INTO users(username, password_hash, role, display_name, group_name, active, created_at) "
            "VALUES(?,?,?,?,?,1,?)",
            (username, _hash_password(password), role, display_name,
             group_name.strip() or None, datetime.now().isoformat())
        )
        conn.commit()
        conn.close()
        _audit(caller_actor, "user_create", target=username,
               detail={"role": role, "display_name": display_name})
        return {"success": True, "message": f"用户 '{username}' 已创建，角色：{ROLE_LABELS.get(role, role)}"}
    except sqlite3.IntegrityError:
        return {"success": False, "message": f"用户名 '{username}' 已存在。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def register_request(username: str, password: str,
                     display_name: str = "", group_name: str = "") -> dict:
    """
    Self-registration: creates user with active=0 (pending approval).
    Only allows 'user' role. No caller_role check needed.
    """
    username = username.strip().lower()
    if not username:
        return {"success": False, "message": "用户名不能为空。"}
    if len(username) < 2 or len(username) > 32:
        return {"success": False, "message": "用户名长度须在 2–32 字符之间。"}
    if not username.replace("_", "").replace("-", "").isalnum():
        return {"success": False, "message": "用户名只能含字母、数字、下划线或连字符。"}
    if not password or len(password) < 6:
        return {"success": False, "message": "密码至少 6 位。"}

    display_name = (display_name or username).strip()
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        if display_name:
            cursor.execute(
                "SELECT 1 FROM users WHERE display_name = ?", (display_name,)
            )
            if cursor.fetchone():
                conn.close()
                return {"success": False, "message": f"显示名称 '{display_name}' 已被其他用户使用。"}
        cursor.execute(
            "INSERT INTO users(username, password_hash, role, display_name, group_name, active, created_at) "
            "VALUES(?,?,?,?,?,0,?)",
            (username, _hash_password(password), "user", display_name,
             group_name.strip() or None, datetime.now().isoformat())
        )
        conn.commit()
        conn.close()
        _audit(username, "register_request", target=username,
               detail={"display_name": display_name})
        return {"success": True, "message": "注册申请已提交，请等待管理员审核通过后登录。"}
    except sqlite3.IntegrityError:
        return {"success": False, "message": f"用户名 '{username}' 已存在。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def list_pending_users() -> list:
    """List users awaiting approval (active=0)."""
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, username, role, display_name, group_name, created_at "
            "FROM users WHERE active = 0 ORDER BY created_at"
        )
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


def approve_user(username: str, role: str = "user", caller_role: str = None,
                 caller_actor: str = None) -> dict:
    """
    Approve a pending user. Only super_admin can approve; admin can only approve as user role.
    """
    username = username.strip().lower()
    if role not in ("user", "admin"):
        return {"success": False, "message": "非法角色。"}
    if caller_role is not None and not _can_act_on(caller_role, role):
        return {"success": False,
                "message": f"权限不足：无法赋予「{ROLE_LABELS.get(role, role)}」角色。"}

    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT active FROM users WHERE username = ?", (username,)
        )
        row = cursor.fetchone()
        if not row:
            conn.close()
            return {"success": False, "message": "未找到该用户。"}
        if row[0] != 0:
            conn.close()
            return {"success": False, "message": "该用户已是活跃状态，无需审批。"}
        cursor.execute(
            "UPDATE users SET active = 1, role = ? WHERE username = ?",
            (role, username)
        )
        conn.commit()
        conn.close()
        _audit(caller_actor, "user_approve", target=username, detail={"role": role})
        return {"success": True, "message": f"已通过 {username} 的注册申请，角色：{ROLE_LABELS.get(role, role)}。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def reject_user(username: str, caller_role: str = None, caller_actor: str = None) -> dict:
    """Reject a pending registration by deleting the user record."""
    username = username.strip().lower()
    if caller_role is not None:
        target = get_user(username)
        if target and not _can_act_on(caller_role, target.get("role", "user")):
            return {"success": False, "message": "权限不足：无法操作该用户。"}

    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT active FROM users WHERE username = ?", (username,))
        row = cursor.fetchone()
        if not row:
            conn.close()
            return {"success": False, "message": "未找到该用户。"}
        if row[0] != 0:
            conn.close()
            return {"success": False, "message": "只能拒绝待审批的注册申请。"}
        cursor.execute("DELETE FROM users WHERE username = ?", (username,))
        conn.commit()
        conn.close()
        _audit(caller_actor, "user_reject", target=username)
        return {"success": True, "message": f"已拒绝 {username} 的注册申请。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def list_users() -> list:
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, username, role, display_name, group_name, active, created_at "
            "FROM users ORDER BY role DESC, username"
        )
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


def change_password(username: str, new_password: str, caller_role: str = None,
                    caller_actor: str = None) -> dict:
    """
    Change a user's password. If caller_role is provided, enforce that the caller
    is allowed to manage the target user (used for admin password reset).
    For self-service (user changes own password) leave caller_role=None.
    """
    username = username.strip().lower()
    if not new_password or len(new_password) < 6:
        return {"success": False, "message": "新密码至少 6 位。"}

    if caller_role is not None:
        target = get_user(username)
        if target and not _can_act_on(caller_role, target.get("role", "user")):
            return {"success": False, "message": "权限不足：无法重置该用户密码。"}

    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE users SET password_hash = ? WHERE username = ?",
            (_hash_password(new_password), username)
        )
        if cursor.rowcount == 0:
            conn.close()
            return {"success": False, "message": "未找到该用户。"}
        conn.commit()
        conn.close()
        # Self-change vs admin-reset is distinguishable by whether caller_actor differs from target.
        action = "password_change" if (caller_actor or username) == username else "password_reset"
        _audit(caller_actor or username, action, target=username)
        return {"success": True, "message": "密码已更新。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def update_user(username: str, role: str = None, display_name: str = None,
                group_name: str = None, active: int = None,
                caller_role: str = None, caller_actor: str = None) -> dict:
    username = username.strip().lower()

    if caller_role is not None:
        target = get_user(username)
        if not target:
            return {"success": False, "message": "未找到该用户。"}
        if not _can_act_on(caller_role, target.get("role", "user")):
            return {"success": False, "message": "权限不足：无法修改该用户。"}
        if role and not _can_act_on(caller_role, role):
            return {"success": False,
                    "message": f"权限不足：无法将用户角色变更为「{ROLE_LABELS.get(role, role)}」。"}

    updates = {}
    if role is not None:
        if role not in ROLES:
            return {"success": False, "message": f"非法角色。"}
        updates["role"] = role
    new_display_name = None
    if display_name is not None:
        new_display_name = display_name.strip()
        updates["display_name"] = new_display_name
    if group_name is not None:
        updates["group_name"] = group_name.strip() or None
    if active is not None:
        updates["active"] = int(bool(active))
    if not updates:
        return {"success": False, "message": "没有需要更新的字段。"}

    sets = ", ".join(f"{k} = ?" for k in updates)
    vals = list(updates.values()) + [username]
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Enforce display_name uniqueness when changing it
        if new_display_name:
            cursor.execute(
                "SELECT username FROM users WHERE display_name = ? AND username != ?",
                (new_display_name, username)
            )
            if cursor.fetchone():
                conn.close()
                return {"success": False, "message": f"显示名称 '{new_display_name}' 已被其他用户使用。"}

        # Get old display_name before update (for cascade rename)
        old_display_name = None
        if new_display_name:
            cursor.execute("SELECT display_name FROM users WHERE username = ?", (username,))
            row = cursor.fetchone()
            if row:
                old_display_name = row[0]

        cursor.execute(f"UPDATE users SET {sets} WHERE username = ?", vals)
        if cursor.rowcount == 0:
            conn.close()
            return {"success": False, "message": "未找到该用户。"}

        # NOTE: We intentionally do NOT cascade-rename historical operator strings
        # in events/surgeries/experiments. Audit log integrity requires that
        # past actions remain attributed to the display_name in effect at the time.
        # If a deliberate rebrand is required, call cascade_rename_operator() explicitly.

        conn.commit()
        conn.close()
        msg = "用户信息已更新。"
        if new_display_name and old_display_name and old_display_name != new_display_name:
            msg += (f"\n注意：历史操作记录仍显示原显示名 '{old_display_name}'。"
                    f" 如需统一回填，请由超级管理员手动执行级联改名。")
        _audit(caller_actor, "user_update", target=username, detail=updates)
        return {"success": True, "message": msg}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def get_user(username: str) -> dict | None:
    username = username.strip().lower()
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, username, role, display_name, group_name, active FROM users WHERE username = ?",
            (username,)
        )
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None
    except Exception:
        return None


def cascade_rename_operator(old_name: str, new_name: str, caller_actor: str = None) -> dict:
    """Update all operator references across events/surgeries/experiments when display_name changes."""
    if not old_name or not new_name or old_name == new_name:
        return {"success": True, "message": "无需更新。", "updated": 0}
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        total = _cascade_rename_operator_cursor(cursor, old_name, new_name)
        conn.commit()
        conn.close()
        _audit(caller_actor, "cascade_rename_operator",
               target=new_name, detail={"from": old_name, "rows": total})
        return {"success": True, "message": f"已将 {total} 条操作记录的操作者更新为 '{new_name}'。", "updated": total}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}", "updated": 0}


def _cascade_rename_operator_cursor(cursor, old_name: str, new_name: str) -> int:
    total = 0
    for table in ("events", "surgeries", "experiments"):
        try:
            cursor.execute(
                f"UPDATE {table} SET operator = ? WHERE operator = ?",
                (new_name, old_name)
            )
            total += cursor.rowcount
        except Exception:
            pass
    return total


def ensure_default_admin() -> bool:
    """Create default admin if no users exist at all. Returns True if created."""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users")
        count = cursor.fetchone()[0]
        conn.close()
        if count == 0:
            from ops.db_migration import _seed_default_admin
            conn2 = sqlite3.connect(DB_PATH)
            c2 = conn2.cursor()
            _seed_default_admin(c2)
            conn2.commit()
            conn2.close()
            return True
        return False
    except Exception:
        return False
