"""
Display ID system.

Per-user preference stored in users.display_pref:
  'auto'   → always show YTAA-#3 style (litter prefix + # + mouse_num)
  'label'  → show YTAA-10 (ear-tag value) when available, else fall back to auto

Display ID format:
  label-based:  litter_prefix + "-" + label_value    e.g. "YTAA-10"
  auto:         litter_prefix + "-#" + mouse_num     e.g. "YTAA-#3"
  no litter:    raw mouse_id                          e.g. "YTAA-1"
"""

import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

_PREF_VALUES = ("auto", "label")


def get_user_display_pref(username: str) -> str:
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT display_pref FROM users WHERE username = ?", (username.strip().lower(),))
        row = cursor.fetchone()
        conn.close()
        if row and row[0] in _PREF_VALUES:
            return row[0]
        return "auto"
    except Exception:
        return "auto"


def set_user_display_pref(username: str, pref: str) -> dict:
    if pref not in _PREF_VALUES:
        return {"success": False, "message": f"无效偏好值，可选：{', '.join(_PREF_VALUES)}"}
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE users SET display_pref = ? WHERE username = ?",
            (pref, username.strip().lower())
        )
        if cursor.rowcount == 0:
            conn.close()
            return {"success": False, "message": "未找到该用户。"}
        conn.commit()
        conn.close()
        return {"success": True, "message": f"展示偏好已设为「{'耳标优先' if pref == 'label' else '自动编号'}」。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def get_display_id(mouse_id: str, pref: str = "auto") -> tuple[str, bool]:
    """
    Returns (display_id, is_auto).
    is_auto=True means the # prefix style was used.
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute(
            "SELECT litter_id, mouse_num FROM mice WHERE mouse_id = ?", (mouse_id,)
        )
        row = cursor.fetchone()
        if not row or not row[0]:
            conn.close()
            return (mouse_id, False)

        litter_id, mouse_num = row

        if pref == "label":
            cursor.execute(
                "SELECT label_value FROM mouse_labels WHERE mouse_id = ? AND label_type = '耳标' LIMIT 1",
                (mouse_id,)
            )
            label_row = cursor.fetchone()
            conn.close()
            if label_row:
                return (f"{litter_id}-{label_row[0]}", False)

        conn.close()
        if mouse_num is not None:
            return (f"{litter_id}-#{mouse_num}", True)
        return (mouse_id, False)

    except Exception:
        return (mouse_id, False)


def batch_get_display_ids(mouse_ids: list, pref: str = "auto") -> dict:
    """
    Returns {mouse_id: (display_id, is_auto)} for a list of mouse IDs.
    More efficient than calling get_display_id() in a loop.
    """
    if not mouse_ids:
        return {}
    result = {}
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        placeholders = ",".join("?" * len(mouse_ids))
        cursor.execute(
            f"SELECT mouse_id, litter_id, mouse_num FROM mice WHERE mouse_id IN ({placeholders})",
            mouse_ids
        )
        mice_info = {r[0]: (r[1], r[2]) for r in cursor.fetchall()}

        label_map = {}
        if pref == "label":
            cursor.execute(
                f"SELECT mouse_id, label_value FROM mouse_labels "
                f"WHERE mouse_id IN ({placeholders}) AND label_type = '耳标'",
                mouse_ids
            )
            for r in cursor.fetchall():
                if r[0] not in label_map:
                    label_map[r[0]] = r[1]

        conn.close()

        for mid in mouse_ids:
            info = mice_info.get(mid)
            if not info or not info[0]:
                result[mid] = (mid, False)
                continue
            litter_id, mouse_num = info
            if pref == "label" and mid in label_map:
                result[mid] = (f"{litter_id}-{label_map[mid]}", False)
            elif mouse_num is not None:
                result[mid] = (f"{litter_id}-#{mouse_num}", True)
            else:
                result[mid] = (mid, False)

        return result
    except Exception:
        return {mid: (mid, False) for mid in mouse_ids}
