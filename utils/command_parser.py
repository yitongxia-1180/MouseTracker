"""
快捷指令解析器 — 将单行文本指令翻译为后端函数调用。

支持的语法：
  move YTAA-1,YTAA-2 to BR001           → transfer_mouse
  log YTAA-1 检查无孕                    → log_event (一般记录)
  born YTAB 6                            → log_event (出生检查)
  died YTAA-1 自然死亡                   → log_death
  mate YTAA-1 x YTBB-2 to BR001         → transfer_mouse + log_event(交配)
"""

import re
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from ops.transfer_mouse import transfer_mouse
from ops.log_event import log_event
from ops.log_death import log_death


def parse_and_execute(command: str, operator: str = None) -> dict:
    """
    解析单行指令并调用对应后端函数。
    返回: {"success": bool, "action": str, "result": {...}, "message": str}
    """
    cmd = command.strip()
    if not cmd:
        return {"success": False, "action": "none", "result": {}, "message": "指令为空。"}

    keyword = cmd.split(maxsplit=1)[0].lower()

    parsers = {
        "move": _parse_move,
        "log":  _parse_log,
        "born": _parse_born,
        "died": _parse_died,
        "mate": _parse_mate,
    }

    parser = parsers.get(keyword)
    if parser is None:
        return {
            "success": False,
            "action": "unknown",
            "result": {},
            "message": (
                f"未知指令 '{keyword}'。支持的指令：\n"
                "  move <ID,...> to <笼号>        — 批量转移\n"
                "  log <ID> <备注>                — 记录一般事件\n"
                "  born <litter_id> <幼仔数>      — 出生检查\n"
                "  died <ID> <死亡方式>            — 死亡归档\n"
                "  mate <公鼠ID> x <母鼠ID> to <笼号> — 配对交配"
            ),
        }

    return parser(cmd, operator=operator)


# ──────────────────────────────────────────────
# 内部解析函数
# ──────────────────────────────────────────────

def _parse_move(cmd: str, operator: str = None) -> dict:
    """move YTAA-1,YTAA-2 to BR001"""
    m = re.fullmatch(
        r"move\s+([A-Za-z0-9,\-\s]+?)\s+to\s+([A-Za-z0-9]+)(?:\s+(.+))?",
        cmd, re.IGNORECASE
    )
    if not m:
        return _syntax_error("move", "move YTAA-1,YTAA-2 to BR001  或  move YTAA-1 to AB002 单笼饲养")

    ids_raw, to_cage, purpose = m.group(1), m.group(2), m.group(3) or ""
    mouse_ids = [i.strip() for i in re.split(r"[,\s]+", ids_raw) if i.strip()]

    result = transfer_mouse(mouse_ids, to_cage, purpose=purpose, operator=operator)
    return {"success": result["success"], "action": "move", "result": result, "message": result["message"]}


def _parse_log(cmd: str, operator: str = None) -> dict:
    """log YTAA-1 备注内容"""
    m = re.fullmatch(r"log\s+(\S+)\s+(.+)", cmd, re.IGNORECASE)
    if not m:
        return _syntax_error("log", "log YTAA-1 检查无孕")

    mouse_id, note = m.group(1), m.group(2)
    result = log_event(mouse_id, "一般记录", {"备注": note})
    return {"success": result["success"], "action": "log", "result": result, "message": result["message"]}


def _parse_born(cmd: str, operator: str = None) -> dict:
    """born YTAB 6  (litter_id + 幼仔数)"""
    m = re.fullmatch(r"born\s+(\S+)\s+(\d+)(?:\s+(.+))?", cmd, re.IGNORECASE)
    if not m:
        return _syntax_error("born", "born YTAB 6  或  born YTAB 8 推定出生2026-04-01")

    litter_id, count, note = m.group(1).upper().strip(), int(m.group(2)), m.group(3) or ""
    details = {"litter_id": litter_id, "幼仔数量": count}
    if note:
        details["备注"] = note

    # born 指令针对整窝记录，事件挂在 litter 的第一只已知鼠上，
    # 或以 litter_id 作为 mouse_id 的占位写法（前端可专门展示）。
    # 这里选择通过查询找到该 litter 的第一只存活鼠来挂载事件。
    import sqlite3
    db_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db'))
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT mouse_id FROM mice WHERE litter_id = ? ORDER BY mouse_num LIMIT 1",
            (litter_id,)
        )
        row = cursor.fetchone()
        conn.close()
    except Exception as e:
        return {"success": False, "action": "born", "result": {}, "message": f"系统错误: {e}"}

    if not row:
        return {
            "success": False, "action": "born", "result": {},
            "message": f"找不到 litter '{litter_id}' 的母鼠，请先登记该窝小鼠。"
        }

    result = log_event(row[0], "出生检查", details)
    return {"success": result["success"], "action": "born", "result": result, "message": result["message"]}


def _parse_died(cmd: str, operator: str = None) -> dict:
    """died YTAA-1 安乐死"""
    m = re.fullmatch(r"died\s+(\S+)\s+(.+)", cmd, re.IGNORECASE)
    if not m:
        return _syntax_error("died", "died YTAA-1 自然死亡  或  died YTAA-2 安乐死 取脑")

    mouse_id, method = m.group(1), m.group(2)
    result = log_death(mouse_id, death_method=method, operator=operator)
    return {"success": result["success"], "action": "died", "result": result, "message": result["message"]}


def _parse_mate(cmd: str, operator: str = None) -> dict:
    """mate YTAA-1 x YTBB-2 to BR001"""
    m = re.fullmatch(
        r"mate\s+(\S+)\s+x\s+(\S+)\s+to\s+([A-Za-z0-9]+)(?:\s+(.+))?",
        cmd, re.IGNORECASE
    )
    if not m:
        return _syntax_error("mate", "mate YTAA-1 x YTBB-2 to BR001")

    male_id, female_id, to_cage, note = m.group(1), m.group(2), m.group(3), m.group(4) or ""

    # 步骤 1：把两只鼠转入繁育笼
    transfer_result = transfer_mouse([male_id, female_id], to_cage, purpose="配对交配",
                                     operator=operator)
    if not transfer_result["success"]:
        return {"success": False, "action": "mate", "result": transfer_result, "message": transfer_result["message"]}

    # 步骤 2：分别为两只鼠写交配事件
    details = {"配对对象": female_id, "目标笼": to_cage}
    if note:
        details["备注"] = note
    log_event(male_id, "交配", details)

    details2 = {"配对对象": male_id, "目标笼": to_cage}
    if note:
        details2["备注"] = note
    log_event(female_id, "交配", details2)

    return {
        "success": True,
        "action": "mate",
        "result": transfer_result,
        "message": f"配对成功：{male_id} × {female_id} → 笼位 [{to_cage}]。"
    }


def _syntax_error(action: str, example: str) -> dict:
    return {
        "success": False,
        "action": action,
        "result": {},
        "message": f"语法错误。正确格式：\n  {example}"
    }


# ──────────────────────────────────────────────
# 本地测试
# ──────────────────────────────────────────────
