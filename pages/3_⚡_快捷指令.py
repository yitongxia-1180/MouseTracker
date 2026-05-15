import streamlit as st
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from utils.command_parser import parse_and_execute
from utils.auth import require_login

st.set_page_config(page_title="快捷指令", page_icon="⚡", layout="wide")
user = require_login()
operator_name = user.get("display_name") or user.get("username", "")
st.title("⚡ 快捷指令中心")
st.caption("用一行文字完成日常操作，无需点击任何按钮。")

# ── 指令输入区 ────────────────────────────────
main_col, help_col = st.columns([3, 1])

with main_col:
    cmd_input = st.text_area(
        "输入指令（每次执行一行）",
        height=100,
        placeholder="例：move YTAA-1 to BR001",
        key=f"cmd_input_{len(st.session_state.get('cmd_history', []))}"
    )

    if st.button("▶ 执行", type="primary", use_container_width=True):
        if cmd_input.strip():
            lines = [l.strip() for l in cmd_input.strip().splitlines() if l.strip()]
            if "cmd_history" not in st.session_state:
                st.session_state["cmd_history"] = []

            results = []
            for line in lines:
                r = parse_and_execute(line, operator=operator_name)
                results.append((line, r))
                st.session_state["cmd_history"].insert(0, (line, r))

            st.markdown("### 本次执行结果")
            for line, r in results:
                if r["success"]:
                    st.success(f"✅ `{line}`\n\n{r['message']}")
                else:
                    st.error(f"❌ `{line}`\n\n{r['message']}")
        else:
            st.warning("请先输入指令。")

with help_col:
    st.markdown("### 📌 语法速查")
    st.markdown("""
| 指令 | 示例 |
|---|---|
| `move` | `move YTAA-1,YTAA-2 to BR001` |
| `log` | `log YTAA-1 检查无孕` |
| `born` | `born YTAB 6` |
| `died` | `died YTAA-1 安乐死` |
| `mate` | `mate YTAA-1 x YTBB-2 to BR001` |

**批量转移：** 多个 ID 用逗号分隔
**目的说明：** 在 `move`/`mate` 末尾直接附加文字
""")

# ── 历史记录 ──────────────────────────────────
st.markdown("---")
st.subheader("🕘 本次会话指令历史")

history = st.session_state.get("cmd_history", [])
if not history:
    st.info("本次会话暂无历史记录。")
else:
    if st.button("🗑️ 清空历史"):
        st.session_state["cmd_history"] = []
        st.rerun()

    for i, (line, r) in enumerate(history):
        icon = "✅" if r["success"] else "❌"
        with st.expander(f"{icon} `{line}`", expanded=(i == 0)):
            if r["success"]:
                st.success(r["message"])
            else:
                st.error(r["message"])
            if r.get("result"):
                st.json(r["result"])
