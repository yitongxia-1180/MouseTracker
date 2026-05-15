import streamlit as st
import pandas as pd
import sys
import os
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from utils.auth import require_login, current_user
from ops.get_inventory import get_inventory
from ops.log_treatment import log_treatment, DEFAULT_TREATMENT_TYPES, get_recent_treatments
from ops.manage_settings import get_setting_json, set_setting_json, push_autocomplete
from ops.manage_labels import add_label, LABEL_TYPES

st.set_page_config(page_title="处置登记", page_icon="💉", layout="wide")
user = require_login()
operator_name = user.get("display_name") or user.get("username", "")

st.title("💉 处置登记")
st.caption("记录腹腔注射、取血、剪脚趾、称重等日常操作。每次提交即时写入，可批量选鼠。")


# ── 数据加载 ──────────────────────────────────
@st.cache_data(ttl=10)
def load_inventory():
    return get_inventory()


def refresh():
    st.cache_data.clear()


inv_result = load_inventory()
if not inv_result["success"]:
    st.error(f"无法加载库存：{inv_result.get('message', '')}")
    st.stop()

inventory = inv_result.get("data", {})

# ── 操作类型列表（默认 + 自定义） ─────────────
custom_cats = get_setting_json("custom_treatment_categories", [])
if not isinstance(custom_cats, list):
    custom_cats = []
all_treatment_types = DEFAULT_TREATMENT_TYPES[:-1] + custom_cats + ["其他（自填）"]

# ── 会话状态初始化 ─────────────────────────────
if "treat_selected_mice" not in st.session_state:
    st.session_state["treat_selected_mice"] = []

# ═══════════════════════════════════════════════
# 上方：小鼠选择器（笼位分组）
# ═══════════════════════════════════════════════
st.subheader("① 选择操作小鼠")

sel_col, info_col = st.columns([2, 1])

with sel_col:
    # Flatten cage list
    all_cages = sorted([
        (ctype, cid)
        for ctype, cages in inventory.items()
        for cid in cages
    ], key=lambda x: x[1])

    cage_labels = [f"{cid}（{ctype}）" for ctype, cid in all_cages]
    cage_map = {label: (ctype, cid) for label, (ctype, cid) in zip(cage_labels, all_cages)}

    if not all_cages:
        st.info("当前没有可选笼位，请先在笼位管理中添加小鼠。")
    else:
        chosen_cage_label = st.selectbox(
            "选择笼位",
            [""] + cage_labels,
            key="treat_cage_select",
            help="先选笼位，再勾选其中的小鼠"
        )

        if chosen_cage_label:
            ctype, cid = cage_map[chosen_cage_label]
            mice_in_cage = [m["ID"] for m in inventory.get(ctype, {}).get(cid, [])]
            if mice_in_cage:
                to_add = st.multiselect(
                    f"{cid} 中的小鼠（可多选）",
                    options=mice_in_cage,
                    default=[],
                    key=f"treat_mice_from_{cid}",
                    help="勾选后点击「加入列表」"
                )
                if st.button("➕ 加入待操作列表", key="treat_add_btn"):
                    added = 0
                    for mid in to_add:
                        if mid not in st.session_state["treat_selected_mice"]:
                            st.session_state["treat_selected_mice"].append(mid)
                            added += 1
                    if added:
                        st.success(f"已加入 {added} 只小鼠。")
                        st.rerun()
                    else:
                        st.info("所选小鼠已在列表中。")
            else:
                st.info("该笼无小鼠。")

with info_col:
    selected_pool = st.session_state["treat_selected_mice"]
    st.markdown(f"**已选 {len(selected_pool)} 只小鼠：**")
    if selected_pool:
        for mid in selected_pool:
            c1, c2 = st.columns([3, 1])
            c1.write(mid)
            if c2.button("✕", key=f"treat_rm_{mid}"):
                st.session_state["treat_selected_mice"].remove(mid)
                st.rerun()
        if st.button("🗑️ 清空列表", key="treat_clear_all"):
            st.session_state["treat_selected_mice"] = []
            st.rerun()
    else:
        st.caption("（尚未选择小鼠）")

st.markdown("---")

# ═══════════════════════════════════════════════
# 中间：操作表单
# ═══════════════════════════════════════════════
st.subheader("② 填写操作详情")

# Autocomplete suggestions
ac_drug = get_setting_json("autocomplete_drug", [])
ac_dose = get_setting_json("autocomplete_dose", [])
ac_notes = get_setting_json("autocomplete_notes", [])

with st.form("treatment_form", clear_on_submit=True):
    col_left, col_right = st.columns(2)

    with col_left:
        treat_date = st.date_input("操作日期 *", value=date.today())
        treat_type_sel = st.selectbox("操作类型 *", all_treatment_types)
        treat_type_custom = ""
        if treat_type_sel == "其他（自填）":
            treat_type_custom = st.text_input("自定义操作类型", placeholder="如：电生理记录")

    with col_right:
        st.markdown("**药物/试剂**")
        drug_input = st.text_input("药物/试剂名称", placeholder="如：生理盐水、AAV-Syn-GFP")
        if ac_drug:
            st.caption("最近使用：" + " | ".join(
                [f"`{v}`" for v in ac_drug[:5]]
            ))

        st.markdown("**剂量**")
        dose_input = st.text_input("剂量", placeholder="如：10 ml/kg、300 nl")
        if ac_dose:
            st.caption("最近使用：" + " | ".join(
                [f"`{v}`" for v in ac_dose[:5]]
            ))

    # Toe clip specific field
    is_toe = "脚趾" in treat_type_sel or (treat_type_custom and "脚趾" in treat_type_custom)
    toe_number = None
    if is_toe:
        toe_number = st.text_input(
            "脚趾号 *",
            placeholder="如：LL（左后左趾）、RR",
            help="此字段将同步写入「多编号」耳标系统"
        )

    notes_input = st.text_area("备注", placeholder="如：动物表现正常，注射顺利", height=80)
    if ac_notes:
        st.caption("最近备注：" + " | ".join(
            [f"`{v}`" for v in ac_notes[:3]]
        ))

    submitted = st.form_submit_button("💾 提交操作记录", type="primary", use_container_width=True)

    if submitted:
        # Validation
        final_type = treat_type_custom.strip() if treat_type_sel == "其他（自填）" else treat_type_sel
        if not final_type:
            st.error("请填写操作类型。")
        elif not st.session_state["treat_selected_mice"]:
            st.error("请先在上方选择操作小鼠。")
        elif is_toe and not toe_number:
            st.error("剪脚趾操作需填写脚趾号。")
        else:
            result = log_treatment(
                mouse_ids=st.session_state["treat_selected_mice"],
                treatment_type=final_type,
                date=treat_date.isoformat(),
                drug=drug_input or None,
                dose=dose_input or None,
                notes=notes_input or None,
                toe_number=toe_number,
                operator=operator_name
            )
            if result["success"]:
                st.success(result["message"])
                # Add new custom type to saved list if truly custom
                if treat_type_sel == "其他（自填）" and final_type:
                    if final_type not in DEFAULT_TREATMENT_TYPES and final_type not in custom_cats:
                        custom_cats.append(final_type)
                        set_setting_json("custom_treatment_categories", custom_cats)
                st.session_state["treat_selected_mice"] = []
                refresh()
                st.rerun()
            else:
                st.error(result["message"])

st.markdown("---")

# ═══════════════════════════════════════════════
# 下方：历史记录
# ═══════════════════════════════════════════════
st.subheader("③ 处置历史")

hist_col1, hist_col2, hist_col3 = st.columns(3)
with hist_col1:
    filter_mouse = st.text_input("按鼠号筛选", placeholder="YTAA-1", key="hist_mouse")
with hist_col2:
    filter_type = st.selectbox("按操作类型", ["全部"] + DEFAULT_TREATMENT_TYPES[:-1] + custom_cats, key="hist_type")
with hist_col3:
    limit = st.number_input("显示条数", min_value=10, max_value=200, value=50, step=10, key="hist_limit")

treatments = get_recent_treatments(
    limit=int(limit),
    mouse_id=filter_mouse.strip() or None,
    treatment_type=filter_type if filter_type != "全部" else None
)

if not treatments:
    st.info("暂无处置记录，或不符合当前筛选条件。")
else:
    rows = []
    for t in treatments:
        d = t.get("details_parsed", {})
        rows.append({
            "日期": t["date"],
            "鼠号": t["mouse_id"],
            "操作类型": t["event_category"],
            "药物/试剂": d.get("药物/试剂", ""),
            "剂量": d.get("剂量", ""),
            "脚趾号": d.get("脚趾号", ""),
            "备注": d.get("备注", ""),
            "操作员": t.get("operator") or "",
        })
    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)

# ─ 侧边栏：自定义操作类型管理 ────────────────
with st.sidebar:
    st.header("⚙️ 操作类型管理")
    with st.expander("➕ 添加自定义类型"):
        with st.form("form_add_cat"):
            new_cat = st.text_input("新操作类型名称", placeholder="如：灌注固定")
            if st.form_submit_button("添加"):
                new_cat = new_cat.strip()
                if not new_cat:
                    st.error("名称不能为空。")
                elif len(new_cat) > 30:
                    st.error("名称过长（最多30字）。")
                elif new_cat in DEFAULT_TREATMENT_TYPES or new_cat in custom_cats:
                    st.warning(f"「{new_cat}」已存在。")
                else:
                    custom_cats.append(new_cat)
                    set_setting_json("custom_treatment_categories", custom_cats)
                    st.success(f"已添加：{new_cat}")
                    st.rerun()

    if custom_cats:
        with st.expander("🗑️ 删除自定义类型"):
            to_del = st.selectbox("选择要删除的类型", custom_cats, key="del_cat")
            if st.button("删除", type="primary"):
                custom_cats.remove(to_del)
                set_setting_json("custom_treatment_categories", custom_cats)
                st.success(f"已删除：{to_del}")
                st.rerun()

    st.markdown("---")
    with st.expander("🏷️ 手动添加标签编号"):
        with st.form("form_add_label"):
            lbl_mouse = st.text_input("鼠号", placeholder="YTAA-1")
            lbl_type = st.selectbox("标签类型", LABEL_TYPES)
            lbl_value = st.text_input("编号/值", placeholder="如：L02（耳号）")
            lbl_date = st.date_input("施标日期", value=date.today())
            if st.form_submit_button("添加标签"):
                if lbl_mouse.strip() and lbl_value.strip():
                    r = add_label(
                        lbl_mouse.strip().upper(),
                        lbl_type, lbl_value.strip(),
                        lbl_date.isoformat(), operator_name
                    )
                    if r["success"]:
                        st.success(r["message"])
                    else:
                        st.error(r["message"])
                else:
                    st.error("鼠号和编号不能为空。")
