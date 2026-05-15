import streamlit as st
import pandas as pd
import sqlite3
import sys
import os
from datetime import datetime, date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from utils.auth import require_login, has_role, current_user
from ops.get_inventory import get_inventory
from ops.transfer_mouse import transfer_mouse
from ops.add_cage import add_cage
from ops.register_new_mouse import register_new_mouse
from ops.update_mouse_info import update_mouse_info
from ops.log_death import log_death
from ops.log_event import log_event
from ops.manage_litters import get_active_litters, update_breeding_status, get_breeding_stages

st.set_page_config(page_title="笼位管理", page_icon="🐁", layout="wide")
user = require_login()
operator_name = user.get("display_name") or user.get("username", "")

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

st.title("🐁 笼位与小鼠管理")

# ── 加载库存 ──────────────────────────────────
@st.cache_data(ttl=5)
def load_inventory():
    return get_inventory()


def refresh():
    st.cache_data.clear()


inv_result = load_inventory()
if not inv_result["success"]:
    st.error(f"无法加载库存：{inv_result['message']}")
    st.stop()

inventory = inv_result.get("data", {})

# ── 布局：左半屏库存 | 右半屏笼内详情 ───────────
left, right = st.columns([1, 2])

with left:
    st.subheader("📦 库存总览")

    # Cage search filter
    cage_search = st.text_input("🔍 搜索笼号", placeholder="输入笼号关键词…", key="cage_search")

    if not inventory:
        st.info("鼠房是空的，请在右侧建立笼位并登记小鼠。")
    else:
        for c_type, cages in sorted(inventory.items()):
            # Filter cages by search term
            if cage_search and cage_search.strip():
                cages = {cid: ml for cid, ml in cages.items()
                         if cage_search.strip().upper() in cid.upper()}
                if not cages:
                    continue

            color = {"breeding": "🟣", "experiment": "🔴", "holding": "🟢"}.get(c_type.lower(), "⚪")
            total_in_type = sum(len(v) for v in cages.values())
            with st.expander(
                f"{color} {c_type} 区（{total_in_type} 只）",
                expanded=True
            ):
                for cage_id, mice_list in sorted(cages.items()):
                    # ⚠️ indicator if any mouse in the cage has no ear tag
                    unlabeled = sum(1 for m in mice_list if m.get("无标签", False))
                    warn = f" ⚠️×{unlabeled}" if unlabeled else ""
                    label = f"🏠 {cage_id}  ({len(mice_list)} 只{warn})"
                    if st.button(label, key=f"cage_{cage_id}", use_container_width=True):
                        st.session_state["selected_cage"] = cage_id
                        st.session_state["selected_type"] = c_type
                        st.rerun()

with right:
    sel_cage = st.session_state.get("selected_cage")
    sel_type = st.session_state.get("selected_type", "")

    if sel_cage is None:
        st.info("← 点击左侧笼号查看详情")
    else:
        cage_mice = inventory.get(sel_type, {}).get(sel_cage, [])
        st.subheader(f"🏠 {sel_cage}  ·  {sel_type}  ·  {len(cage_mice)} 只")

        if not cage_mice:
            st.info("该笼目前没有小鼠。")
        else:
            df = pd.DataFrame(cage_mice)
            # Drop internal column before display
            display_df = df.drop(columns=["无标签"], errors="ignore")
            display_df.insert(0, "选择", False)

            # Add ⚠️ to ID column for unlabeled mice
            if "无标签" in df.columns:
                display_df["ID"] = display_df["ID"].apply(
                    lambda mid: f"⚠️ {mid}" if df.loc[df["ID"] == mid, "无标签"].any() else mid
                )

            # All columns except "选择" should be read-only
            disabled_cols = [c for c in display_df.columns if c != "选择"]
            edited = st.data_editor(
                display_df,
                use_container_width=True,
                hide_index=True,
                disabled=disabled_cols,
                column_config={"选择": st.column_config.CheckboxColumn("选择", default=False)},
                key=f"editor_{sel_cage}"
            )

            # Strip ⚠️ prefix when extracting checked IDs
            raw_checked = edited.loc[edited["选择"] == True, "ID"].tolist()
            checked_ids = [mid.replace("⚠️ ", "").strip() for mid in raw_checked]

            # ── 批量操作区 ────────────────────────
            if checked_ids:
                st.markdown(f"**已选 {len(checked_ids)} 只：** {', '.join(checked_ids)}")
                op_type = st.radio(
                    "操作类型",
                    ["🚀 转移笼盒", "💀 安乐死", "💕 交配合笼"],
                    horizontal=True,
                    key="op_type_radio"
                )

                if op_type == "🚀 转移笼盒":
                    all_cages = sorted([
                        cid for ctype, cages in inventory.items() for cid in cages
                        if cid != sel_cage
                    ])
                    if all_cages:
                        target_cage = st.selectbox("目标笼位", all_cages, key="transfer_target")
                    else:
                        target_cage = st.text_input("目标笼位（手动输入）", key="transfer_target_manual")
                    purpose = st.text_input("转移目的（可留空）", key="transfer_purpose")
                    if st.button("✅ 确认转移", type="primary"):
                        if not target_cage or not target_cage.strip():
                            st.error("请选择或输入目标笼位。")
                        else:
                            result = transfer_mouse(checked_ids, target_cage, purpose=purpose,
                                                    operator=operator_name)
                            if result["success"]:
                                st.success(result["message"])
                                refresh()
                                st.rerun()
                            else:
                                st.error(result["message"])

                elif op_type == "💀 安乐死":
                    death_options = ["安乐死", "自然死亡", "意外死亡", "脱颈", "实验中死亡", "其他（自填）"]
                    death_sel = st.selectbox("死亡方式", death_options, key="euthanize_method")
                    death_custom = ""
                    if death_sel == "其他（自填）":
                        death_custom = st.text_input("请填写死亡方式", key="euthanize_custom")
                    death_method = death_custom.strip() if death_sel == "其他（自填）" else death_sel
                    euthanize_purpose = st.text_input("目的/原因（可留空）", key="euthanize_purpose")
                    euthanize_date = st.date_input("日期", value=date.today(), key="euthanize_date")
                    if st.button("💀 确认归档", type="primary"):
                        if death_sel == "其他（自填）" and not death_custom.strip():
                            st.error("请填写死亡方式。")
                        else:
                            # Pre-validate all mice are eligible (alive, not deleted, exist).
                            # This makes per-mouse log_death failures during the loop very unlikely,
                            # so we don't end up with partial commits.
                            preflight_errs = []
                            try:
                                vconn = sqlite3.connect(DB_PATH)
                                vc = vconn.cursor()
                                vc.execute("PRAGMA table_info(mice)")
                                vmcols = {c[1] for c in vc.fetchall()}
                                for mid in checked_ids:
                                    cols = "status" + (", deleted_at" if "deleted_at" in vmcols else "")
                                    vc.execute(
                                        f"SELECT {cols} FROM mice WHERE mouse_id = ?",
                                        (mid.upper().strip(),)
                                    )
                                    row = vc.fetchone()
                                    if not row:
                                        preflight_errs.append(f"{mid}: 查无此鼠")
                                        continue
                                    if row[0] == 'Dead':
                                        preflight_errs.append(f"{mid}: 已被标记死亡")
                                        continue
                                    if "deleted_at" in vmcols and row[1]:
                                        preflight_errs.append(f"{mid}: 已在回收站中")
                                vconn.close()
                            except Exception as ex:
                                preflight_errs.append(f"预检查失败: {ex}")

                            if preflight_errs:
                                for e in preflight_errs:
                                    st.error(e)
                                st.error("已取消归档，未写入任何记录。")
                            else:
                                errs = []
                                for mid in checked_ids:
                                    r = log_death(mid, death_method, euthanize_purpose,
                                                  date=euthanize_date.isoformat(),
                                                  operator=operator_name)
                                    if not r["success"]:
                                        errs.append(f"{mid}: {r['message']}")
                                if errs:
                                    for e in errs:
                                        st.error(e)
                                    st.warning("部分小鼠归档失败；已成功的不会自动撤销，请人工核对。")
                                else:
                                    st.success(f"已归档 {len(checked_ids)} 只小鼠的死亡记录")
                                refresh()
                                st.rerun()

                elif op_type == "💕 交配合笼":
                    sex_map = {m["ID"]: m.get("性别", "") for m in cage_mice}
                    st.markdown("**角色分配**（按性别自动识别，可调整）")
                    mate_cols_ui = st.columns(min(len(checked_ids), 4))
                    role_assign = {}
                    for i, mid in enumerate(checked_ids):
                        sex = sex_map.get(mid, "")
                        with mate_cols_ui[i % len(mate_cols_ui)]:
                            role_assign[mid] = st.selectbox(
                                mid,
                                ["公（父本）", "母（母本）"],
                                index=1 if sex == "母" else 0,
                                key=f"mate_role_{mid}"
                            )
                    all_cages_mate = sorted([
                        cid for ctype, cages in inventory.items() for cid in cages
                    ])
                    if all_cages_mate:
                        mate_target = st.selectbox("目标笼位", all_cages_mate, key="mate_target")
                    else:
                        mate_target = st.text_input("目标笼位", key="mate_target_manual")
                    if st.button("💕 确认合笼", type="primary"):
                        # Validate role composition: must have at least one 父本 and one 母本
                        roles_chosen = [role_assign.get(mid, "") for mid in checked_ids]
                        n_father = sum(1 for r in roles_chosen if "父本" in r)
                        n_mother = sum(1 for r in roles_chosen if "母本" in r)
                        if not mate_target or not mate_target.strip():
                            st.error("请选择目标笼位。")
                        elif n_father < 1 or n_mother < 1:
                            st.error("交配合笼需至少选择 1 只父本和 1 只母本。")
                        else:
                            result = transfer_mouse(checked_ids, mate_target, purpose="交配合笼",
                                                    operator=operator_name)
                            if result["success"]:
                                # Log mating event for each mouse
                                for mid in checked_ids:
                                    role = role_assign.get(mid, "公（父本）")
                                    mate_details = {
                                        "配对角色": "父本" if "父本" in role else "母本",
                                        "转入笼": mate_target,
                                        "配对对象": ", ".join(m for m in checked_ids if m != mid)
                                    }
                                    log_event(mid, "交配合笼", mate_details,
                                              operator=operator_name)
                                st.success(f"已将 {', '.join(checked_ids)} 转入 {mate_target} 并记录交配事件")
                                refresh()
                                st.rerun()
                            else:
                                st.error(result["message"])

        # ── 笼位操作（管理员）──────────────────────
        if has_role("admin"):
            st.markdown("---")
            with st.expander("🗑️ 删除此笼位（移至回收站）"):
                st.warning(f"将笼位 **{sel_cage}** 移入回收站。笼内小鼠将变为「游离」状态。")
                confirm_del = st.text_input(
                    "输入笼号确认删除", placeholder=sel_cage, key="confirm_cage_del"
                )
                if st.button("确认删除笼位", type="primary", key="delete_cage_btn"):
                    if confirm_del.strip().upper() != sel_cage.strip().upper():
                        st.error("笼号不匹配，取消操作。")
                    else:
                        conn = None
                        try:
                            conn = sqlite3.connect(DB_PATH)
                            cursor = conn.cursor()
                            cursor.execute("PRAGMA foreign_keys = ON")
                            cursor.execute("BEGIN TRANSACTION")
                            # Detach mice
                            cursor.execute(
                                "UPDATE mice SET current_cage = NULL WHERE current_cage = ?",
                                (sel_cage,)
                            )
                            # Soft delete cage
                            cursor.execute(
                                "UPDATE cages SET deleted_at = ?, deleted_by = ? WHERE cage_id = ?",
                                (datetime.now().isoformat(), operator_name, sel_cage)
                            )
                            conn.commit()
                            from ops import audit_log as _al
                            _al.write(operator_name, "cage_soft_delete", target=sel_cage)
                            st.session_state.pop("selected_cage", None)
                            st.session_state.pop("selected_type", None)
                            st.success(f"笼位 {sel_cage} 已移入回收站。")
                            refresh()
                            st.rerun()
                        except Exception as ex:
                            if conn:
                                conn.rollback()
                            st.error(f"删除失败：{ex}")
                        finally:
                            if conn:
                                conn.close()

st.markdown("---")

# ── 繁育状态跟踪 ──────────────────────────────
with st.expander("🍼 繁育状态跟踪", expanded=False):
    active_litters = get_active_litters()
    stages = get_breeding_stages()

    if not active_litters:
        st.info("目前没有进行中的繁育记录。")
    else:
        st.caption(f"共 {len(active_litters)} 窝进行中")
        for lt in active_litters:
            lt_id    = lt["litter_id"]
            lt_cage  = lt.get("cage_id") or "—"
            lt_dob   = lt.get("dob") or "—"
            lt_status = lt.get("breeding_status") or stages[0]
            cols = st.columns([2, 2, 2, 3, 1])
            cols[0].markdown(f"**{lt_id}**")
            cols[1].caption(f"笼 {lt_cage}")
            cols[2].caption(f"生 {lt_dob}")
            new_status = cols[3].selectbox(
                "状态", stages,
                index=stages.index(lt_status) if lt_status in stages else 0,
                key=f"lt_status_{lt_id}",
                label_visibility="collapsed"
            )
            if cols[4].button("保存", key=f"lt_save_{lt_id}"):
                r = update_breeding_status(lt_id, new_status, operator=operator_name)
                if r["success"]:
                    st.success(r["message"])
                    st.rerun()
                else:
                    st.error(r["message"])

st.markdown("---")

# ── 侧边栏：操作表单 ──────────────────────────
with st.sidebar:
    st.header("⚙️ 操作面板")

    with st.expander("🏗️ 建立新笼位"):
        with st.form("form_add_cage"):
            col1, col2 = st.columns(2)
            prefix = col1.text_input("前缀（两位字母）", placeholder="如 AB")
            number = col2.text_input("编号（可选）", placeholder="如 001")
            cage_type = st.selectbox("类型", ["holding", "breeding", "experiment"])
            location = st.text_input("位置（可选）", placeholder="如 A架-3排-2号")
            submitted = st.form_submit_button("建立笼位")
            if submitted:
                prefix_clean = prefix.strip()
                if not prefix_clean:
                    st.error("前缀不能为空。")
                elif not prefix_clean.isalpha():
                    st.error("前缀只能包含字母。")
                else:
                    r = add_cage(prefix_clean, number.strip() or None,
                                 cage_type, location.strip() or None)
                    if r["success"]:
                        st.success(r["message"])
                        st.session_state["_new_cage_id"] = r["cage_id"]
                        refresh()
                        st.rerun()
                    else:
                        st.error(r["message"])

    with st.expander("🐭 登记新小鼠"):
        with st.form("form_register"):
            litter_id = st.text_input("Litter ID（字母编号）", placeholder="如 YTAA")
            sex = st.selectbox("性别", ["未登记", "公", "母"])
            dob = st.date_input("出生日期", value=None)
            cage_options = sorted([cid for ctype, cages in inventory.items() for cid in cages])
            current_cage = st.selectbox("当前笼位", [""] + cage_options)
            source = st.text_input("来源", placeholder="自繁/购买/借用")
            strain = st.text_input("品系", placeholder="C57/fvb/cd1")
            father_id = st.text_input("父亲 ID（可选）")
            mother_id = st.text_input("母亲 ID（可选）")
            submitted = st.form_submit_button("登记小鼠")
            if submitted:
                litter_clean = litter_id.strip().upper()
                if not litter_clean:
                    st.error("Litter ID 不能为空。")
                elif not litter_clean.isalpha():
                    st.error("Litter ID 只能包含字母。")
                elif len(litter_clean) > 10:
                    st.error("Litter ID 过长（最多10位）。")
                else:
                    r = register_new_mouse(
                        litter_id=litter_clean,
                        sex=sex,
                        dob=dob.isoformat() if dob else None,
                        current_cage=current_cage if current_cage else None,
                        source=source.strip() if source else None,
                        strain=strain.strip() if strain else None,
                        father_id=father_id.strip().upper() if father_id.strip() else None,
                        mother_id=mother_id.strip().upper() if mother_id.strip() else None,
                    )
                    if r["success"]:
                        st.success(r["message"])
                        refresh()
                    else:
                        st.error(r["message"])

    with st.expander("🐭 批量登记小鼠"):
        tab_l1, tab_l2 = st.tabs(["⚡ 快速登记", "📋 逐只详情"])

        with tab_l1:
            st.caption("快速模式：同一窝所有仔鼠性别相同时使用")
            with st.form("form_batch_l1"):
                bl1_litter = st.text_input("Litter ID", placeholder="如 YTAA")
                bl1_count  = st.number_input("登记数量", min_value=1, max_value=50, value=4, step=1)
                bl1_sex    = st.selectbox("性别（统一）", ["未登记", "公", "母"])
                bl1_dob    = st.date_input("出生日期", value=None)
                bl1_cage   = st.selectbox("当前笼位", [""] + sorted([
                    cid for ctype, cages in inventory.items() for cid in cages
                ]))
                bl1_strain = st.text_input("品系（可选）", placeholder="C57")
                bl1_source = st.text_input("来源（可选）", placeholder="自繁")
                if st.form_submit_button("批量登记", type="primary"):
                    lc = bl1_litter.strip().upper()
                    if not lc or not lc.replace("-", "").isalnum():
                        st.error("Litter ID 格式有误。")
                    else:
                        successes, failures = [], []
                        for _ in range(int(bl1_count)):
                            r = register_new_mouse(
                                litter_id=lc,
                                sex=bl1_sex,
                                dob=bl1_dob.isoformat() if bl1_dob else None,
                                current_cage=bl1_cage if bl1_cage else None,
                                strain=bl1_strain.strip() or None,
                                source=bl1_source.strip() or None,
                                operator=operator_name,
                            )
                            if r["success"]:
                                successes.append(r["mouse_id"])
                            else:
                                failures.append(r["message"])
                        if successes:
                            st.success(f"已登记 {len(successes)} 只：{', '.join(successes)}")
                            refresh()
                        for f in failures:
                            st.error(f)

        with tab_l2:
            st.caption("详细模式：为每只仔鼠分别填写信息")
            bl2_litter = st.text_input("Litter ID", placeholder="如 YTAA", key="bl2_litter")
            bl2_count  = st.number_input("卡片数量", min_value=1, max_value=20, value=4, step=1,
                                         key="bl2_count")
            bl2_cage_opts = [""] + sorted([cid for ctype, cages in inventory.items() for cid in cages])

            if bl2_litter.strip():
                cards_data = []
                for i in range(int(bl2_count)):
                    with st.expander(f"仔鼠 {i+1}", expanded=(i == 0)):
                        c1, c2 = st.columns(2)
                        sex_i    = c1.selectbox("性别", ["未登记", "公", "母"], key=f"bl2_sex_{i}")
                        dob_i    = c2.date_input("出生日期", value=None, key=f"bl2_dob_{i}")
                        cage_i   = st.selectbox("笼位", bl2_cage_opts, key=f"bl2_cage_{i}")
                        strain_i = st.text_input("品系", key=f"bl2_strain_{i}", placeholder="C57")
                        cards_data.append({
                            "sex": sex_i,
                            "dob": dob_i.isoformat() if dob_i else None,
                            "cage": cage_i if cage_i else None,
                            "strain": strain_i.strip() or None,
                        })

                if st.button("📋 提交全部卡片", type="primary", key="bl2_submit"):
                    lc2 = bl2_litter.strip().upper()
                    if not lc2 or not lc2.replace("-", "").isalnum():
                        st.error("Litter ID 格式有误。")
                    else:
                        ok_ids, errs = [], []
                        for card in cards_data:
                            r = register_new_mouse(
                                litter_id=lc2,
                                sex=card["sex"],
                                dob=card["dob"],
                                current_cage=card["cage"],
                                strain=card["strain"],
                                operator=operator_name,
                            )
                            if r["success"]:
                                ok_ids.append(r["mouse_id"])
                            else:
                                errs.append(r["message"])
                        if ok_ids:
                            st.success(f"已登记 {len(ok_ids)} 只：{', '.join(ok_ids)}")
                            refresh()
                        for e in errs:
                            st.error(e)
            else:
                st.info("请先填写 Litter ID 后展开卡片。")

    with st.expander("✏️ 修正基础信息"):
        with st.form("form_update"):
            mouse_id_upd = st.text_input("鼠号", placeholder="如 YTAA-1")
            sex_upd = st.selectbox("性别", ["（不修改）", "公", "母", "未登记"])
            dob_upd = st.date_input("出生日期（不填则不修改）", value=None)
            cage_upd = st.text_input("纠正笼位（不填则不修改）")
            strain_upd = st.text_input("品系（不填则不修改）")
            submitted = st.form_submit_button("保存修正")
            if submitted:
                mid_clean = mouse_id_upd.strip().upper()
                if not mid_clean:
                    st.warning("请填写鼠号。")
                else:
                    kwargs = {}
                    if sex_upd != "（不修改）":
                        kwargs["sex"] = sex_upd
                    if dob_upd:
                        kwargs["dob"] = dob_upd.isoformat()
                    if cage_upd.strip():
                        kwargs["current_cage"] = cage_upd.strip().upper()
                    if strain_upd.strip():
                        kwargs["strain"] = strain_upd.strip()
                    if kwargs:
                        r = update_mouse_info(mid_clean, caller_role=user.get("role"), **kwargs)
                        if r["success"]:
                            st.success(r["message"])
                            refresh()
                        else:
                            st.error(r["message"])
                    else:
                        st.warning("请至少填写一个需要修正的字段。")

    # ── 建笼后可选转入小鼠 ─────────────────────
    if st.session_state.get("_new_cage_id"):
        new_cid = st.session_state["_new_cage_id"]
        st.markdown("---")
        st.markdown(f"**从现有笼位转入小鼠到 {new_cid}**（可选）")

        src_cages = sorted([cid for ctype, cages in inventory.items() for cid in cages if cid != new_cid])
        if src_cages:
            src_cage = st.selectbox("来源笼位", src_cages, key="new_cage_src")
            src_mice_list = []
            for ctype, cages in inventory.items():
                if src_cage in cages:
                    src_mice_list = [m["ID"] for m in cages[src_cage]]
                    break
            if src_mice_list:
                selected_src_mice = st.multiselect(
                    "选择要转入的小鼠", src_mice_list, key="new_cage_mice"
                )
                if selected_src_mice and st.button("✅ 确认转入", key="new_cage_transfer"):
                    r = transfer_mouse(selected_src_mice, new_cid, purpose="建笼转入",
                                      operator=operator_name)
                    if r["success"]:
                        st.success(r["message"])
                        st.session_state.pop("_new_cage_id", None)
                        refresh()
                        st.rerun()
                    else:
                        st.error(r["message"])

        if st.button("跳过", key="new_cage_skip"):
            st.session_state.pop("_new_cage_id", None)
            st.rerun()
