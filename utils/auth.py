"""
Shared authentication helper for all Streamlit pages.

Usage at the top of every page:
    from utils.auth import require_login, current_user, has_role

    user = require_login()   # shows login form and st.stop() if not authenticated
"""
import sys
import os
import time
import streamlit as st

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))


def require_login() -> dict:
    """
    Check that the user is logged in. If not, show login form and stop the page.
    Returns the user dict on success.
    """
    _run_startup_once()

    # Handle sidebar search redirect from other pages
    if st.session_state.get("_sidebar_search_q"):
        try:
            st.switch_page("pages/11_🌐_全局搜索.py")
        except Exception:
            st.query_params["q"] = st.session_state.pop("_sidebar_search_q", "")

    user = st.session_state.get("user")
    if user:
        _render_sidebar_user(user)
        return user

    _render_login_form()
    st.stop()


def current_user() -> dict | None:
    return st.session_state.get("user")


def has_role(min_role: str) -> bool:
    """
    Returns True if current user has at least min_role.
    Role hierarchy: user < admin < super_admin
    """
    order = {"user": 0, "admin": 1, "super_admin": 2}
    user = current_user()
    if not user:
        return False
    return order.get(user.get("role", "user"), 0) >= order.get(min_role, 0)


def logout():
    u = st.session_state.get("user") or {}
    try:
        from ops import audit_log
        audit_log.write(
            u.get("display_name") or u.get("username", ""),
            "logout", target=u.get("username")
        )
    except Exception:
        pass
    st.session_state.pop("user", None)
    st.rerun()


# ─────────────────────────────────────────────────────────────────────────────


def _run_startup_once():
    """Run migration + ensure admin exactly once per Streamlit server process."""
    if st.session_state.get("_startup_done"):
        return
    try:
        from ops.db_migration import run_migration
        result = run_migration()
        if not result.get("success", False):
            st.warning(f"⚠️ 数据库初始化异常: {result.get('message', '未知错误')}")
        else:
            from ops.manage_users import ensure_default_admin
            ensure_default_admin()
            st.session_state["_startup_done"] = True
    except Exception as e:
        st.warning(f"⚠️ 启动初始化异常: {e}")
        st.session_state["_startup_done"] = True


def _is_first_run() -> bool:
    """True iff the database contains only the seeded default admin
    (i.e. one user, named 'admin', untouched). Used to show the bootstrap
    credentials hint exactly once during initial setup."""
    try:
        import sqlite3, os as _os
        db_path = _os.path.join(_os.path.dirname(__file__), '..', 'mouse_tracker.db')
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute("SELECT username, last_login_at FROM users")
        rows = cur.fetchall()
        conn.close()
        return (len(rows) == 1
                and rows[0][0] == 'admin'
                and not rows[0][1])
    except Exception:
        return False


def _render_login_form():
    col_l, col_c, col_r = st.columns([1, 2, 1])
    with col_c:
        st.markdown("## 🐁 MouseTracker 登录")
        if _is_first_run():
            st.info("**首次启动**：默认账号 `admin` / `admin123`，登录后请立即修改密码。")

        # Per-form-render snapshot of lock state for the typed username
        # (we look it up only after the user submits, since we don't know who they are yet)
        with st.form("login_form", clear_on_submit=False):
            username = st.text_input("用户名", placeholder="admin")
            password = st.text_input("密码", type="password")
            submitted = st.form_submit_button(
                "登录", type="primary", use_container_width=True
            )

        if submitted:
            uname = (username or "").strip()
            if not uname or not password:
                st.error("请填写用户名和密码。")
                return

            from ops.manage_users import (
                verify_user, get_login_state, COOLDOWN_SECONDS, LOCKOUT_SECONDS,
            )
            from ops import audit_log

            # Persistent lockout check (DB-backed so it survives tab/browser restarts)
            state = get_login_state(uname)
            if state["is_locked"]:
                st.error(f"账号 {uname} 已被锁定，请 {state['seconds_remaining']} 秒后再试。")
                audit_log.write(uname, "login_locked", target=uname, success=False,
                                detail={"remaining_s": state["seconds_remaining"]})
                return

            # Cross-attempt cooldown (kept in session_state — tab-local nuisance limiter)
            now = time.time()
            last_attempt = st.session_state.get("_login_last_attempt", 0)
            if now - last_attempt < COOLDOWN_SECONDS:
                st.warning(f"请稍候再试（{COOLDOWN_SECONDS} 秒冷却）。")
                return
            st.session_state["_login_last_attempt"] = now

            user = verify_user(uname, password)
            if user:
                st.session_state["user"] = user
                st.session_state["_login_last_attempt"] = 0
                audit_log.write(user.get("display_name") or user["username"],
                                "login_success", target=user["username"])
                st.rerun()
            else:
                # Re-check state to know if THIS failure tipped us into a lock
                state2 = get_login_state(uname)
                if state2["is_locked"]:
                    st.error(f"错误次数过多，登录已锁定 {state2['seconds_remaining']} 秒。")
                    audit_log.write(uname, "login_locked", target=uname, success=False,
                                    detail={"fail_count": state2["fail_count"]})
                else:
                    remaining_attempts = max(0, 5 - state2["fail_count"])
                    if state2["exists"] and remaining_attempts > 0:
                        st.error(f"用户名或密码错误。剩余 {remaining_attempts} 次机会即锁定。")
                    else:
                        st.error("用户名或密码错误，或账号已被禁用。")
                    audit_log.write(uname, "login_failed", target=uname, success=False,
                                    detail={"fail_count": state2["fail_count"]})

        # Registration button below login form
        st.markdown("---")
        if st.button("📝 注册新账号", use_container_width=True):
            _show_registration_dialog()


@st.dialog("📝 注册新账号", width="large")
def _show_registration_dialog():
    st.markdown("填写以下信息提交注册申请，等待管理员审核后即可登录。")
    with st.form("registration_form"):
        reg_username = st.text_input("用户名 *", placeholder="字母、数字、下划线或连字符")
        reg_password = st.text_input("密码 *（至少6位）", type="password")
        reg_password2 = st.text_input("确认密码 *", type="password")
        reg_display = st.text_input("显示名称", placeholder="如：张三（可与用户名相同）")
        reg_group = st.text_input("所属组（可选）", placeholder="如：imaging-team")
        submitted = st.form_submit_button("提交注册申请", type="primary", use_container_width=True)

    if submitted:
        if not reg_username.strip() or not reg_password or not reg_password2:
            st.error("请填写用户名和密码。")
            return
        if reg_password != reg_password2:
            st.error("两次输入的密码不一致。")
            return
        from ops.manage_users import register_request
        r = register_request(
            username=reg_username.strip(),
            password=reg_password,
            display_name=reg_display.strip() or reg_username.strip(),
            group_name=reg_group.strip() or ""
        )
        if r["success"]:
            st.success(r["message"])
        else:
            st.error(r["message"])


def _render_sidebar_user(user: dict):
    with st.sidebar:
        search_q = st.text_input(
            "🌐 全局搜索",
            placeholder="鼠号、笼号、基因名称…",
            key="_sidebar_search",
            label_visibility="collapsed"
        )
        if search_q and search_q.strip():
            st.session_state["_sidebar_search_q"] = search_q.strip()
            st.rerun()

        st.markdown("---")
        role_labels = {"user": "普通用户", "admin": "管理员", "super_admin": "超级管理员"}
        st.caption(
            f"👤 {user.get('display_name') or user.get('username', '')}  "
            f"（{role_labels.get(user.get('role'), user.get('role', ''))}）"
        )
        col_a, col_b = st.columns(2)
        if col_a.button("退出登录", key="_logout_btn", use_container_width=True):
            logout()
        if col_b.button("📚 说明", key="_help_btn", use_container_width=True):
            try:
                st.switch_page("pages/10_📚_说明书.py")
            except Exception:
                pass
