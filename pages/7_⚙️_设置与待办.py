import streamlit as st
import pandas as pd
import sqlite3
import json
import sys
import os
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from utils.auth import require_login, has_role, current_user
from ops.manage_settings import get_setting, set_setting, get_setting_int, get_setting_json, set_setting_json
from ops.manage_todos import (
    add_todo, get_all_todos,
    complete_todo, snooze_todo, unsnooze_todo, delete_todo
)
from ops.manage_users import (
    create_user, list_users, change_password, update_user,
    list_pending_users, approve_user, reject_user,
    ROLES, ROLE_LABELS
)
from ops.manage_display_id import get_user_display_pref, set_user_display_pref
from ops.manage_litters import get_breeding_stages
from ops.get_inventory import get_inventory

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


@st.cache_data(ttl=30)
def load_mice_ids():
    r = get_inventory()
    if not r["success"]:
        return []
    return sorted([
        m["ID"]
        for ctype, cages in r["data"].items()
        for cage_id, mice in cages.items()
        for m in mice
    ])


st.set_page_config(page_title="设置与待办", page_icon="⚙️", layout="wide")
user = require_login()

st.title("⚙️ 设置与待办")

# Tab visibility depends on role
is_admin = has_role("admin")
is_super = has_role("super_admin")

tab_names = ["📋 待办管理", "🔔 基础设置", "🏷️ 显示偏好"]
if is_admin:
    tab_names.append("👥 用户管理")
    tab_names.append("🗑️ 回收站")
if is_super:
    tab_names.append("💾 数据备份")

tabs = st.tabs(tab_names)

# ═══════════════════════════════════════════════════════════════
# Tab 0 ── 待办管理
# ═══════════════════════════════════════════════════════════════
with tabs[0]:
    st.subheader("📋 自定义待办")

    alive_mice = load_mice_ids()

    # ── 新建待办 ───────────────────────────────────
    with st.expander("➕ 新建待办", expanded=False):
        with st.form("form_new_todo"):
            todo_title = st.text_input("待办内容 *", placeholder="如：检查 BR001 笼是否产仔")
            c1, c2 = st.columns(2)
            with c1:
                todo_due = st.date_input("截止日期（可选）", value=None)
            with c2:
                todo_mice = st.multiselect(
                    "关联小鼠（最多 32 只，可选）",
                    alive_mice,
                    help="选择与此待办相关的小鼠"
                )
            if len(todo_mice) > 32:
                st.warning("关联小鼠已超过 32 只限制，将截取前 32 只。")
                todo_mice = todo_mice[:32]

            if st.form_submit_button("创建待办", type="primary"):
                title = todo_title.strip()
                if not title:
                    st.error("请填写待办内容。")
                else:
                    r = add_todo(
                        title=title,
                        due_date=todo_due.isoformat() if todo_due else None,
                        linked_mice=todo_mice,
                        created_by=user.get("username")
                    )
                    if r["success"]:
                        st.success(r["message"])
                        st.cache_data.clear()
                        st.rerun()
                    else:
                        st.error(r["message"])

    # ── 待办列表 ────────────────────────────────────
    st.markdown("### 当前待办")
    snooze_days = get_setting_int("snooze_days", 5)
    todos = get_all_todos(include_dismissed=False)
    today_str = date.today().isoformat()

    active = [t for t in todos if not t["done"] and not t.get("dismissed_at")
              and (not t.get("snoozed_until") or t["snoozed_until"] < today_str)]
    snoozed = [t for t in todos if not t["done"] and not t.get("dismissed_at")
               and t.get("snoozed_until") and t["snoozed_until"] >= today_str]
    done_list = [t for t in todos if t["done"] and not t.get("dismissed_at")]

    if not todos:
        st.info("暂无待办事项。")
    else:
        def render_todo_row(t: dict, show_actions: bool = True):
            is_overdue = (t.get("due_date") and t["due_date"] < today_str and not t["done"])
            due_str = f"⏰ {t['due_date']}" if t.get("due_date") else "无截止日期"
            if is_overdue:
                due_str = f"🔴 **已逾期：{t['due_date']}**"

            linked = t.get("linked_mice", [])
            linked_str = f"🐭 {', '.join(linked[:6])}" + ("…" if len(linked) > 6 else "") if linked else ""

            c1, c2 = st.columns([5, 3])
            with c1:
                prefix = "✅ ~~" if t["done"] else "☐ "
                suffix = "~~" if t["done"] else ""
                st.markdown(f"{prefix}{t['title']}{suffix}")
                st.caption(f"{due_str}  {linked_str}")
            with c2:
                if show_actions and not t["done"]:
                    btn_cols = st.columns(3)
                    if btn_cols[0].button("✅", key=f"done_{t['id']}", help="完成"):
                        complete_todo(t["id"])
                        st.rerun()
                    if btn_cols[1].button("💤", key=f"snooze_{t['id']}", help=f"推迟{snooze_days}天"):
                        snooze_todo(t["id"], snooze_days)
                        st.rerun()
                    if btn_cols[2].button("🗑️", key=f"del_{t['id']}", help="删除"):
                        delete_todo(t["id"])
                        st.rerun()
                elif show_actions and t["done"]:
                    if st.button("🗑️ 删除", key=f"deldone_{t['id']}"):
                        delete_todo(t["id"])
                        st.rerun()
            st.markdown("<hr style='margin:4px 0;border-color:#eee'>", unsafe_allow_html=True)

        if active:
            st.markdown(f"**未完成（{len(active)}）**")
            for t in active:
                render_todo_row(t)

        if snoozed:
            with st.expander(f"💤 已推迟（{len(snoozed)}）"):
                for t in snoozed:
                    st.markdown(f"推迟至 {t['snoozed_until']} ——  {t['title']}")
                    if st.button("取消推迟", key=f"unsnooze_{t['id']}"):
                        unsnooze_todo(t["id"])
                        st.rerun()

        if done_list:
            with st.expander(f"✅ 已完成（{len(done_list)}）"):
                for t in done_list:
                    render_todo_row(t, show_actions=True)


# ═══════════════════════════════════════════════════════════════
# Tab 1 ── 基础设置
# ═══════════════════════════════════════════════════════════════
with tabs[1]:
    st.subheader("🔔 基础提醒参数")

    with st.form("form_basic_settings"):
        c1, c2, c3 = st.columns(3)
        wean_days = c1.number_input(
            "离乳提醒日龄（天）",
            min_value=1, max_value=60,
            value=get_setting_int("wean_age_days", 21),
            help="仔鼠达到此日龄时在首页显示离乳提醒"
        )
        mate_days = c2.number_input(
            "合笼后检孕提醒（天）",
            min_value=1, max_value=60,
            value=get_setting_int("mate_check_days", 21),
            help="交配合笼后多少天提醒检查是否怀孕"
        )
        snooze_d = c3.number_input(
            "待办推迟天数",
            min_value=1, max_value=30,
            value=get_setting_int("snooze_days", 5)
        )
        if st.form_submit_button("💾 保存设置", type="primary"):
            set_setting("wean_age_days", str(wean_days))
            set_setting("mate_check_days", str(mate_days))
            set_setting("snooze_days", str(snooze_d))
            from ops import audit_log as _al
            _al.write(
                user.get("display_name") or user.get("username", ""),
                "settings_update", target="basic",
                detail={"wean_age_days": int(wean_days),
                        "mate_check_days": int(mate_days),
                        "snooze_days": int(snooze_d)}
            )
            st.success("设置已保存。")

    st.markdown("---")
    st.subheader("🏷️ 实验室名称")
    st.caption("显示在页面标题和浏览器标签上。仅超级管理员可修改。留空恢复默认。")
    current_lab = get_setting("lab_name", "") or ""
    if has_role("super_admin"):
        with st.form("form_lab_name"):
            new_lab = st.text_input(
                "实验室名称",
                value=current_lab,
                max_chars=50,
                placeholder="例如：张三课题组 / Smith Lab",
            )
            if st.form_submit_button("保存实验室名称"):
                cleaned = new_lab.strip()
                r = set_setting("lab_name", cleaned)
                if r.get("success"):
                    from ops import audit_log as _al
                    _al.write(
                        user.get("display_name") or user.get("username", ""),
                        "settings_update", target="lab_name",
                        detail={"new": cleaned, "old": current_lab},
                    )
                    st.success("已保存。刷新页面查看新标题。")
                    st.rerun()
                else:
                    st.error(r.get("message", "保存失败"))
    else:
        st.text_input("实验室名称（只读）", value=current_lab, disabled=True)

    st.markdown("---")
    st.subheader("🍼 繁育阶段配置")
    st.caption("自定义繁育进度的阶段名称，按顺序排列（最后一项视为「完成」）")

    current_stages = get_breeding_stages()
    stages_text = st.text_area(
        "阶段列表（每行一个）",
        value="\n".join(current_stages),
        height=150,
        key="stages_editor"
    )
    if st.button("💾 保存阶段配置", key="save_stages"):
        new_stages = [s.strip() for s in stages_text.splitlines() if s.strip()]
        if len(new_stages) < 2:
            st.error("至少需要 2 个阶段。")
        else:
            import json
            set_setting("breeding_stages", json.dumps(new_stages, ensure_ascii=False))
            from ops import audit_log as _al
            _al.write(
                user.get("display_name") or user.get("username", ""),
                "breeding_stages_update", target="settings",
                detail={"stages": new_stages}
            )
            st.success(f"已保存 {len(new_stages)} 个阶段。")

    st.markdown("---")
    st.subheader("🔑 修改密码")
    with st.form("form_change_pw"):
        old_pw = st.text_input("当前密码", type="password")
        new_pw = st.text_input("新密码（至少6位）", type="password")
        new_pw2 = st.text_input("确认新密码", type="password")
        if st.form_submit_button("修改密码", type="primary"):
            from ops.manage_users import verify_user
            if not old_pw:
                st.error("请输入当前密码。")
            elif not new_pw or len(new_pw) < 6:
                st.error("新密码至少 6 位。")
            elif new_pw != new_pw2:
                st.error("两次输入的新密码不一致。")
            else:
                uid = user.get("username", "")
                check = verify_user(uid, old_pw)
                if not check:
                    st.error("当前密码错误。")
                else:
                    r = change_password(uid, new_pw, caller_actor=uid)
                    if r["success"]:
                        st.success("密码已修改，请重新登录。")
                        st.session_state.pop("user", None)
                        st.rerun()
                    else:
                        st.error(r["message"])


# ═══════════════════════════════════════════════════════════════
# Tab 2 ── 显示偏好
# ═══════════════════════════════════════════════════════════════
with tabs[2]:
    st.subheader("🏷️ 鼠号显示偏好")
    st.markdown("""
    鼠号有两种展示风格：

    | 风格 | 示例 | 说明 |
    |---|---|---|
    | **自动编号** | `YTAA-#3` | 始终显示系统自动分配的序号，带 `#` 前缀 |
    | **耳标优先** | `YTAA-10` | 若该鼠已有耳标，则用耳标号显示；否则退回自动编号 |

    此设置仅影响您自己的界面，不影响其他用户或数据库。
    """)
    username_key = user.get("username", "")
    current_pref = get_user_display_pref(username_key)
    pref_options  = ["auto", "label"]
    pref_labels   = {"auto": "自动编号（YTAA-#3）", "label": "耳标优先（YTAA-10）"}
    new_pref = st.radio(
        "选择偏好",
        pref_options,
        index=pref_options.index(current_pref) if current_pref in pref_options else 0,
        format_func=lambda p: pref_labels[p],
        horizontal=True
    )
    if st.button("💾 保存偏好", key="save_display_pref"):
        r = set_user_display_pref(username_key, new_pref)
        if r["success"]:
            st.success(r["message"])
        else:
            st.error(r["message"])


# ═══════════════════════════════════════════════════════════════
# Tab 3 ── 用户管理（admin only）
# ═══════════════════════════════════════════════════════════════
if is_admin:
    with tabs[3]:
        st.subheader("👥 用户管理")

        # ── Determine caller capabilities (used both above and below) ──
        caller_role = user.get("role", "user")
        caller_actor = user.get("display_name") or user.get("username", "")
        is_super = (caller_role == "super_admin")

        users = list_users()
        if users:
            # Read lockout state in one query for display
            try:
                conn_lk = sqlite3.connect(DB_PATH)
                conn_lk.row_factory = sqlite3.Row
                clk = conn_lk.cursor()
                clk.execute("SELECT username, fail_count, lock_until, last_login_at FROM users")
                # Convert each Row to a plain dict so we can use .get() etc.
                lockmap = {r["username"]: dict(r) for r in clk.fetchall()}
                conn_lk.close()
            except Exception:
                lockmap = {}

            from datetime import datetime as _dt

            def _lock_label(uname):
                row = lockmap.get(uname)
                if not row:
                    return ""
                lu = row["lock_until"]
                if lu:
                    try:
                        if _dt.fromisoformat(lu) > _dt.now():
                            return "🔒 锁定中"
                    except (ValueError, TypeError):
                        pass
                fc = row["fail_count"] or 0
                if fc > 0:
                    return f"⚠️ {fc} 次失败"
                return ""

            df_users = pd.DataFrame(users)[
                ["username", "display_name", "role", "group_name", "active"]
            ]
            df_users.columns = ["用户名", "显示名", "角色", "组", "启用"]
            df_users["角色"] = df_users["角色"].map(ROLE_LABELS).fillna(df_users["角色"])
            df_users["启用"] = df_users["启用"].map({1: "✅", 0: "❌"})
            df_users["登录状态"] = df_users["用户名"].apply(_lock_label)
            df_users["上次登录"] = df_users["用户名"].apply(
                lambda u: (lockmap.get(u, {}).get("last_login_at") or "—")[:19]
            )
            st.dataframe(df_users, use_container_width=True, hide_index=True)

            # ── Unlock controls ────────────────────────
            locked_users = [
                u for u, row in lockmap.items()
                if row["lock_until"] and _dt.fromisoformat(row["lock_until"]) > _dt.now()
            ] if lockmap else []
            if locked_users:
                with st.expander(f"🔓 解锁被锁定的账号（{len(locked_users)} 个）", expanded=True):
                    unlock_target = st.selectbox(
                        "选择要解锁的账号", locked_users, key="unlock_sel"
                    )
                    if st.button("🔓 解锁", key="unlock_btn"):
                        from ops.manage_users import admin_unlock_user
                        ru = admin_unlock_user(unlock_target,
                                               caller_role=caller_role,
                                               caller_actor=caller_actor)
                        if ru["success"]:
                            st.success(ru["message"])
                            st.rerun()
                        else:
                            st.error(ru["message"])
        else:
            st.info("暂无用户。")

        # ── Pending approvals (super_admin only) ─────
        if is_super:
            pending = list_pending_users()
            if pending:
                st.markdown("---")
                st.markdown(f"### 🔔 待审批注册（{len(pending)} 人）")
                for p in pending:
                    with st.container():
                        pc1, pc2, pc3 = st.columns([2, 1, 1])
                        pc1.markdown(
                            f"**{p['username']}** "
                            f"（{p.get('display_name', '')}）"
                            f"  {p.get('group_name', '')}"
                            f"<br><small>申请于 {p.get('created_at', '—')[:10]}</small>",
                            unsafe_allow_html=True
                        )
                        approval_role = pc2.selectbox(
                            "角色", ["user", "admin"],
                            format_func=lambda r: ROLE_LABELS.get(r, r),
                            key=f"approve_role_{p['username']}"
                        )
                        btn_cols = pc3.columns(2)
                        if btn_cols[0].button("✅ 通过", key=f"approve_{p['username']}"):
                            ar = approve_user(p['username'], approval_role,
                                              caller_role=caller_role, caller_actor=caller_actor)
                            if ar["success"]:
                                st.success(ar["message"])
                            else:
                                st.error(ar["message"])
                            st.rerun()
                        if btn_cols[1].button("❌ 拒绝", key=f"reject_{p['username']}"):
                            rr = reject_user(p['username'], caller_role=caller_role,
                                             caller_actor=caller_actor)
                            if rr["success"]:
                                st.success(rr["message"])
                            else:
                                st.error(rr["message"])
                            st.rerun()

        # Role options the caller is allowed to assign (super_admin excluded from all)
        assignable_roles = ["user"] if not is_super else ["user", "admin"]

        # Users this caller may modify (strictly lower role; super_admin sees everyone except self)
        if is_super:
            manageable_users = [u for u in users if u["username"] != user.get("username")]
        else:
            manageable_users = [u for u in users
                                if u.get("role") == "user"
                                and u["username"] != user.get("username")]

        st.markdown("---")
        st.markdown("### ✏️ 创建/修改用户")
        col_create, col_edit = st.columns(2)

        with col_create:
            st.markdown("**创建新用户**")
            if not is_super:
                st.caption("（普通管理员只能创建「普通用户」级别账号）")
            with st.form("form_create_user"):
                new_uname = st.text_input("用户名（字母/数字/下划线）")
                new_pw_u = st.text_input("初始密码", type="password")
                new_role = st.selectbox(
                    "角色",
                    assignable_roles,
                    format_func=lambda r: ROLE_LABELS.get(r, r)
                )
                new_disp = st.text_input("显示名（中文姓名）", placeholder="如：张三")
                new_grp = st.text_input("所属组（可选）", placeholder="如：imaging-team")
                if st.form_submit_button("创建用户", type="primary"):
                    r = create_user(new_uname, new_pw_u, new_role, new_disp, new_grp,
                                    caller_role=caller_role, caller_actor=caller_actor)
                    if r["success"]:
                        st.success(r["message"])
                        st.rerun()
                    else:
                        st.error(r["message"])

        with col_edit:
            st.markdown("**修改用户**")
            if not is_super:
                st.caption("（普通管理员只能修改「普通用户」级别账号；管理员/超级管理员账号需由超级管理员处理）")
            if manageable_users:
                with st.form("form_edit_user"):
                    edit_unames = [u["username"] for u in manageable_users]
                    edit_target = st.selectbox("选择用户", edit_unames)
                    if is_super:
                        edit_role = st.selectbox(
                            "新角色（不改则保持原值）",
                            ["（不修改）", "user", "admin"],
                            format_func=lambda r: r if r == "（不修改）" else ROLE_LABELS.get(r, r)
                        )
                    else:
                        edit_role = "（不修改）"
                    edit_active = st.selectbox("账号状态", ["（不修改）", "启用", "禁用"])
                    reset_pw = st.text_input("重置密码（留空不修改）", type="password")

                    if st.form_submit_button("保存修改"):
                        if not edit_target:
                            st.warning("没有可选用户。")
                        else:
                            kwargs = {}
                            if edit_role != "（不修改）":
                                kwargs["role"] = edit_role
                            if edit_active == "启用":
                                kwargs["active"] = 1
                            elif edit_active == "禁用":
                                kwargs["active"] = 0

                            did_anything = False
                            if kwargs:
                                did_anything = True
                                r = update_user(edit_target, caller_role=caller_role,
                                                caller_actor=caller_actor, **kwargs)
                                if r["success"]:
                                    st.success("用户信息已更新。")
                                else:
                                    st.error(r["message"])
                            if reset_pw.strip():
                                did_anything = True
                                r2 = change_password(edit_target, reset_pw.strip(),
                                                     caller_role=caller_role,
                                                     caller_actor=caller_actor)
                                if r2["success"]:
                                    st.success(f"用户 {edit_target} 密码已重置。")
                                else:
                                    st.error(r2["message"])
                            if not did_anything:
                                st.warning("未修改任何字段。")
                            if did_anything:
                                st.rerun()
            else:
                st.info("当前没有您可以修改的账号。")

    # ═══════════════════════════════════════════════════════════════
    # Tab ── 回收站（admin only）
    # ═══════════════════════════════════════════════════════════════
    recycle_tab_idx = tab_names.index("🗑️ 回收站") if "🗑️ 回收站" in tab_names else None
    if recycle_tab_idx is not None:
     with tabs[recycle_tab_idx]:
        st.subheader("🗑️ 回收站")
        st.caption("软删除的小鼠和笼位。超过 10 天的记录将在此页面可手动永久删除。")

        try:
            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            # ── Deleted mice ────────────────────────────────────
            cursor.execute("PRAGMA table_info(mice)")
            mice_cols = {r[1] for r in cursor.fetchall()}

            if "deleted_at" in mice_cols:
                cursor.execute("""
                    SELECT mouse_id, litter_id, sex, dob, current_cage,
                           deleted_at, deleted_by
                    FROM mice WHERE deleted_at IS NOT NULL
                    ORDER BY deleted_at DESC
                """)
                del_mice = [dict(r) for r in cursor.fetchall()]
            else:
                del_mice = []

            # ── Deleted cages ────────────────────────────────────
            cursor.execute("PRAGMA table_info(cages)")
            cage_cols = {r[1] for r in cursor.fetchall()}
            if "deleted_at" in cage_cols:
                cursor.execute("""
                    SELECT cage_id, cage_type, setup_date, deleted_at, deleted_by
                    FROM cages WHERE deleted_at IS NOT NULL
                    ORDER BY deleted_at DESC
                """)
                del_cages = [dict(r) for r in cursor.fetchall()]
            else:
                del_cages = []
            conn.close()
        except Exception as e:
            st.error(f"读取回收站失败：{e}")
            del_mice, del_cages = [], []

        ten_days_ago = (date.today() - timedelta(days=10)).isoformat()

        # Mice section
        st.markdown("#### 已删除小鼠")
        if not del_mice:
            st.info("回收站中无已删除小鼠。")
        else:
            df_del = pd.DataFrame(del_mice)
            df_del.columns = ["鼠号", "Litter", "性别", "出生日期", "原笼位", "删除时间", "操作人"]
            st.dataframe(df_del, use_container_width=True, hide_index=True)

            col_r, col_p = st.columns(2)
            with col_r:
                restore_mid = st.selectbox(
                    "恢复小鼠",
                    [m["mouse_id"] for m in del_mice],
                    key="restore_mouse_sel"
                )
                if st.button("↩️ 恢复该小鼠", key="restore_mouse_btn"):
                    try:
                        conn2 = sqlite3.connect(DB_PATH)
                        conn2.execute(
                            "UPDATE mice SET deleted_at = NULL, deleted_by = NULL WHERE mouse_id = ?",
                            (restore_mid,)
                        )
                        conn2.commit()
                        conn2.close()
                        from ops import audit_log as _al
                        _al.write(user.get("display_name") or user.get("username", ""),
                                  "mouse_restore", target=restore_mid)
                        st.success(f"{restore_mid} 已恢复。")
                        st.rerun()
                    except Exception as ex:
                        st.error(str(ex))
            with col_p:
                old_mice = [m["mouse_id"] for m in del_mice
                            if m.get("deleted_at", "9999") < ten_days_ago]
                if old_mice:
                    purge_mid = st.selectbox(
                        "永久删除（>10天）",
                        old_mice,
                        key="purge_mouse_sel"
                    )
                    # Show what will be cascade-deleted
                    cascade_counts = {}
                    try:
                        conn_pc = sqlite3.connect(DB_PATH)
                        cpc = conn_pc.cursor()
                        for tbl in ("genotypes", "events", "surgeries",
                                    "experiment_participants", "mouse_labels"):
                            try:
                                cpc.execute(
                                    f"SELECT COUNT(*) FROM {tbl} WHERE mouse_id = ?",
                                    (purge_mid,)
                                )
                                n = cpc.fetchone()[0]
                                if n:
                                    cascade_counts[tbl] = n
                            except Exception:
                                pass
                        conn_pc.close()
                    except Exception:
                        pass

                    st.warning(
                        f"⚠️ 永久删除将通过外键级联删除该鼠的 "
                        f"**所有基因型、事件、手术、实验参与、标签** 记录，操作不可撤销！"
                    )
                    if cascade_counts:
                        st.caption(
                            "将一同删除：" + "  ·  ".join(
                                f"{k}: {v} 条" for k, v in cascade_counts.items()
                            )
                        )
                    confirm_purge_m = st.text_input(
                        "输入鼠号确认永久删除", placeholder=purge_mid, key="confirm_purge_m"
                    )
                    if st.button("🔥 永久删除", key="purge_mouse_btn", type="primary"):
                        if confirm_purge_m.strip().upper() != purge_mid.strip().upper():
                            st.error("鼠号不匹配，取消操作。")
                        else:
                            conn3 = None
                            try:
                                conn3 = sqlite3.connect(DB_PATH)
                                # FK ON to ensure CASCADE actually fires
                                conn3.execute("PRAGMA foreign_keys = ON")
                                conn3.execute("DELETE FROM mice WHERE mouse_id = ?", (purge_mid,))
                                conn3.commit()
                                from ops import audit_log as _al
                                _al.write(user.get("display_name") or user.get("username", ""),
                                          "mouse_purge", target=purge_mid,
                                          detail=cascade_counts)
                                st.success(f"{purge_mid} 及其所有关联记录已永久删除。")
                                st.rerun()
                            except Exception as ex:
                                st.error(str(ex))
                            finally:
                                if conn3:
                                    conn3.close()
                else:
                    st.info("没有超过 10 天的已删除小鼠。")

        # Cages section
        st.markdown("#### 已删除笼位")
        if not del_cages:
            st.info("回收站中无已删除笼位。")
        else:
            df_del_c = pd.DataFrame(del_cages)
            df_del_c.columns = ["笼号", "类型", "建立日期", "删除时间", "操作人"]
            st.dataframe(df_del_c, use_container_width=True, hide_index=True)

            col_rc, col_pc = st.columns(2)
            with col_rc:
                restore_cid = st.selectbox(
                    "恢复笼位",
                    [c["cage_id"] for c in del_cages],
                    key="restore_cage_sel"
                )
                if st.button("↩️ 恢复该笼位", key="restore_cage_btn"):
                    try:
                        conn4 = sqlite3.connect(DB_PATH)
                        conn4.execute(
                            "UPDATE cages SET deleted_at = NULL, deleted_by = NULL WHERE cage_id = ?",
                            (restore_cid,)
                        )
                        conn4.commit()
                        conn4.close()
                        from ops import audit_log as _al
                        _al.write(user.get("display_name") or user.get("username", ""),
                                  "cage_restore", target=restore_cid)
                        st.success(f"笼位 {restore_cid} 已恢复。")
                        st.rerun()
                    except Exception as ex:
                        st.error(str(ex))
            with col_pc:
                old_cages = [c["cage_id"] for c in del_cages
                             if c.get("deleted_at", "9999") < ten_days_ago]
                if old_cages:
                    purge_cid = st.selectbox(
                        "永久删除笼位（>10天）",
                        old_cages,
                        key="purge_cage_sel"
                    )
                    # mice.current_cage is NOT a declared FK in the schema, so deleting a cage
                    # leaves orphan references on any mouse that still points to it. Surface this.
                    orphan_count = 0
                    try:
                        conn_oc = sqlite3.connect(DB_PATH)
                        coc = conn_oc.cursor()
                        coc.execute(
                            "SELECT COUNT(*) FROM mice WHERE current_cage = ?", (purge_cid,)
                        )
                        orphan_count = coc.fetchone()[0]
                        conn_oc.close()
                    except Exception:
                        pass

                    st.warning(
                        "⚠️ 永久删除笼位不会级联影响 events / surgeries 中的笼号引用，"
                        "但仍指向此笼的小鼠将变成孤儿引用。"
                    )
                    if orphan_count:
                        st.caption(
                            f"当前仍有 **{orphan_count}** 只小鼠的 current_cage 指向此笼"
                            f"——建议先把它们转走或软删除。"
                        )
                    confirm_purge_c = st.text_input(
                        "输入笼号确认永久删除", placeholder=purge_cid, key="confirm_purge_c"
                    )
                    if st.button("🔥 永久删除笼位", key="purge_cage_btn", type="primary"):
                        if confirm_purge_c.strip().upper() != purge_cid.strip().upper():
                            st.error("笼号不匹配，取消操作。")
                        else:
                            conn5 = None
                            try:
                                conn5 = sqlite3.connect(DB_PATH)
                                conn5.execute("DELETE FROM cages WHERE cage_id = ?", (purge_cid,))
                                conn5.commit()
                                from ops import audit_log as _al
                                _al.write(user.get("display_name") or user.get("username", ""),
                                          "cage_purge", target=purge_cid,
                                          detail={"orphan_mice": orphan_count})
                                st.success(f"笼位 {purge_cid} 已永久删除。")
                                st.rerun()
                            except Exception as ex:
                                st.error(str(ex))
                            finally:
                                if conn5:
                                    conn5.close()
                else:
                    st.info("没有超过 10 天的已删除笼位。")

    # ═══════════════════════════════════════════════════════════════
    # Tab ── 数据备份（super_admin only）
    # ═══════════════════════════════════════════════════════════════
    backup_tab_idx = tab_names.index("💾 数据备份") if "💾 数据备份" in tab_names else None
    if backup_tab_idx is not None:
     with tabs[backup_tab_idx]:
        st.subheader("💾 数据库备份")
        st.caption("下载当前数据库到本地。备份文件为 SQLite 格式，可用 DB Browser for SQLite 打开查看。")

        operator_name_bk = user.get("display_name") or user.get("username", "")

        db_file = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')
        if os.path.exists(db_file):
            with open(db_file, "rb") as f:
                db_bytes = f.read()
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            dl_name = f"mouse_tracker_backup_{ts}.db"

            clicked = st.download_button(
                label="⬇️ 下载数据库备份",
                data=db_bytes,
                file_name=dl_name,
                mime="application/octet-stream",
                type="primary"
            )
            if clicked:
                conn_bk = None
                try:
                    conn_bk = sqlite3.connect(db_file)
                    conn_bk.execute(
                        "INSERT INTO backup_log(action, operator, timestamp, notes) VALUES(?,?,?,?)",
                        ("download", operator_name_bk, datetime.now().isoformat(), dl_name)
                    )
                    conn_bk.commit()
                    st.success(f"已记录备份日志：{dl_name}")
                except Exception as ex:
                    st.warning(f"备份文件已下载，但写入日志失败：{ex}")
                finally:
                    if conn_bk:
                        conn_bk.close()
                from ops import audit_log as _al
                _al.write(operator_name_bk, "backup_download", target=dl_name,
                          detail={"size_bytes": len(db_bytes)})

            st.markdown("---")
            st.markdown("**备份记录**")
            try:
                conn_log = sqlite3.connect(db_file)
                conn_log.row_factory = sqlite3.Row
                cl = conn_log.cursor()
                cl.execute(
                    "SELECT action, operator, timestamp, notes FROM backup_log ORDER BY id DESC LIMIT 30"
                )
                log_rows = [dict(r) for r in cl.fetchall()]
                conn_log.close()
                if log_rows:
                    df_log = pd.DataFrame(log_rows)
                    df_log.columns = ["操作", "操作人", "时间", "备注"]
                    st.dataframe(df_log, use_container_width=True, hide_index=True)
                else:
                    st.info("暂无备份记录。")
            except Exception as e:
                st.error(f"读取备份记录失败：{e}")
        else:
            st.error("找不到数据库文件。")
