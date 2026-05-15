import sqlite3
import os
import json
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')

DEFAULT_TREATMENT_TYPES = [
    "腹腔注射", "皮下注射", "静脉注射", "灌胃",
    "取血", "剪脚趾（基因鉴定）", "造模", "称重",
    "检查/观察", "其他"
]


def log_treatment(
    mouse_ids: list,
    treatment_type: str,
    date: str = None,
    drug: str = None,
    dose: str = None,
    notes: str = None,
    toe_number: str = None,
    operator: str = None,
) -> dict:
    """
    Log a daily treatment/procedure for one or more mice.
    Stores into events table (event_category = treatment_type).
    If treatment_type contains '脚趾', also adds a mouse_labels entry.
    Updates autocomplete lists in settings.
    """
    if not mouse_ids:
        return {"success": False, "message": "请至少选择一只小鼠。"}

    treatment_type = treatment_type.strip()
    if not treatment_type:
        return {"success": False, "message": "操作类型不能为空。"}
    if len(treatment_type) > 50:
        return {"success": False, "message": "操作类型名称过长（最多 50 字）。"}

    mouse_ids = [mid.upper().strip() for mid in mouse_ids if mid and mid.strip()]
    if not mouse_ids:
        return {"success": False, "message": "无效的小鼠编号列表。"}

    if date is None:
        date = datetime.now().strftime('%Y-%m-%d')

    details = {}
    if drug and drug.strip():
        details["药物/试剂"] = drug.strip()
    if dose and dose.strip():
        details["剂量"] = dose.strip()
    if toe_number and toe_number.strip():
        details["脚趾号"] = toe_number.strip()
    if notes and notes.strip():
        details["备注"] = notes.strip()

    details_json = json.dumps(details, ensure_ascii=False)
    is_toe_clip = "脚趾" in treatment_type

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("BEGIN TRANSACTION")

        cursor.execute("PRAGMA table_info(mice)")
        cols = {r[1] for r in cursor.fetchall()}
        status_filter = "status = 'Alive' OR status IS NULL" if 'status' in cols else "1=1"

        # Verify all mice exist and are alive
        placeholders = ",".join("?" * len(mouse_ids))
        cursor.execute(
            f"SELECT mouse_id FROM mice WHERE mouse_id IN ({placeholders}) "
            f"AND ({status_filter})",
            mouse_ids
        )
        found = {r[0] for r in cursor.fetchall()}
        missing = [mid for mid in mouse_ids if mid not in found]
        if missing:
            conn.close()
            return {"success": False,
                    "message": f"以下小鼠不存在或已死亡：{', '.join(missing)}"}

        # Check events table has operator column
        cursor.execute("PRAGMA table_info(events)")
        event_cols = {r[1] for r in cursor.fetchall()}
        has_operator_col = 'operator' in event_cols

        errors = []
        for mouse_id in mouse_ids:
            try:
                if has_operator_col:
                    cursor.execute(
                        "INSERT INTO events(mouse_id, date, event_category, details, operator) "
                        "VALUES(?,?,?,?,?)",
                        (mouse_id, date, treatment_type, details_json, operator)
                    )
                else:
                    cursor.execute(
                        "INSERT INTO events(mouse_id, date, event_category, details) "
                        "VALUES(?,?,?,?)",
                        (mouse_id, date, treatment_type, details_json)
                    )

                # Toe clip → also add to mouse_labels
                if is_toe_clip and toe_number and toe_number.strip():
                    # Check mouse_labels table exists
                    cursor.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='mouse_labels'"
                    )
                    if cursor.fetchone():
                        cursor.execute(
                            "INSERT INTO mouse_labels(mouse_id, label_type, label_value, "
                            "date_applied, operator) VALUES(?,?,?,?,?)",
                            (mouse_id, "脚趾剪", toe_number.strip(), date, operator)
                        )
            except sqlite3.IntegrityError as e:
                errors.append(f"{mouse_id}: {e}")

        if errors:
            conn.rollback()
            return {"success": False, "message": "部分记录失败：" + "; ".join(errors)}

        conn.commit()

        # Update autocomplete in settings (best-effort, non-fatal)
        try:
            from ops.manage_settings import push_autocomplete
            if drug and drug.strip():
                push_autocomplete("autocomplete_drug", drug.strip())
            if dose and dose.strip():
                push_autocomplete("autocomplete_dose", dose.strip())
            if notes and notes.strip():
                push_autocomplete("autocomplete_notes", notes.strip())
        except Exception:
            pass

        return {
            "success": True,
            "message": f"已为 {len(mouse_ids)} 只小鼠记录「{treatment_type}」操作。"
        }

    except Exception as e:
        if conn:
            conn.rollback()
        return {"success": False, "message": f"系统错误：{e}"}
    finally:
        if conn:
            conn.close()


# Categories written by other modules (NOT treatments).
# Update this list whenever a new non-treatment event_category is introduced.
_NON_TREATMENT_CATEGORIES = (
    "转移",          # transfer_mouse
    "死亡归档",      # log_death
    "交配合笼",      # Pages/1 mating
    "交配",          # command_parser._parse_mate
    "出生检查",      # command_parser._parse_born
    "一般记录",      # command_parser._parse_log
)


def _treatment_categories():
    """Return the set of category names considered to be treatments."""
    cats = set(t for t in DEFAULT_TREATMENT_TYPES if t != "其他")
    try:
        from ops.manage_settings import get_setting_json
        custom = get_setting_json("custom_treatment_categories", [])
        if isinstance(custom, list):
            cats.update(c for c in custom if isinstance(c, str) and c.strip())
    except Exception:
        pass
    return cats


def get_recent_treatments(limit: int = 100, mouse_id: str = None,
                          treatment_type: str = None) -> list:
    """
    Return recent treatment events from the events table.

    Filtering strategy: an event is a treatment if its category is in the
    known treatment whitelist (DEFAULT_TREATMENT_TYPES ∪ custom_treatment_categories).
    As a safety net, categories produced by other modules (transfer/death/mating/etc.)
    are also explicitly excluded so a misconfigured custom list cannot leak them in.
    """
    try:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        whitelist = _treatment_categories()
        params = []
        clauses = []

        if treatment_type:
            # Caller pinned a specific category — must still be a real treatment one.
            t = treatment_type.strip()
            if t not in whitelist:
                conn.close()
                return []
            clauses.append("event_category = ?")
            params.append(t)
        elif whitelist:
            placeholders = ",".join("?" * len(whitelist))
            clauses.append(f"event_category IN ({placeholders})")
            params.extend(sorted(whitelist))
        else:
            # No whitelist configured at all — fall back to blacklist.
            non_ph = ",".join("?" * len(_NON_TREATMENT_CATEGORIES))
            clauses.append(f"event_category NOT IN ({non_ph})")
            params.extend(_NON_TREATMENT_CATEGORIES)

        if mouse_id:
            clauses.append("mouse_id = ?")
            params.append(mouse_id.upper().strip())

        where = " AND ".join(clauses) if clauses else "1=1"
        params.append(max(1, min(limit, 500)))

        cursor.execute(
            f"SELECT id, mouse_id, date, event_category, details, operator "
            f"FROM events WHERE {where} "
            f"ORDER BY date DESC, id DESC LIMIT ?",
            params
        )
        rows = []
        for r in cursor.fetchall():
            d = dict(r)
            try:
                d["details_parsed"] = json.loads(d["details"] or "{}")
            except Exception:
                d["details_parsed"] = {}
            rows.append(d)
        conn.close()
        return rows
    except Exception:
        return []
