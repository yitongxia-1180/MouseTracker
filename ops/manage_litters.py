import sqlite3
import os
import json
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def get_breeding_stages() -> list:
    try:
        conn = _connect()
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM settings WHERE key = 'breeding_stages'")
        row = cursor.fetchone()
        conn.close()
        if row:
            return json.loads(row["value"])
        return ["合笼", "取出父亲", "确认怀孕", "产仔", "离乳"]
    except Exception:
        return ["合笼", "取出父亲", "确认怀孕", "产仔", "离乳"]


def create_litter(litter_id: str, cage_id: str = None, dob: str = None,
                  parent_ids: list = None, parent_roles: dict = None,
                  notes: str = "", operator: str = None) -> dict:
    """
    Create a new litter record.
    parent_ids: list of mouse_ids
    parent_roles: {mouse_id: "父" | "母"} optional
    """
    litter_id = litter_id.strip().upper()
    if not litter_id:
        return {"success": False, "message": "Litter ID 不能为空。"}

    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute("SELECT litter_id FROM litters WHERE litter_id = ?", (litter_id,))
        if cursor.fetchone():
            return {"success": False, "message": f"Litter '{litter_id}' 已存在。"}

        now = datetime.now().isoformat()
        cursor.execute(
            "INSERT INTO litters(litter_id, cage_id, dob, breeding_status, notes, created_at, created_by) "
            "VALUES(?,?,?,?,?,?,?)",
            (litter_id, cage_id, dob, "合笼", notes, now, operator)
        )

        if parent_ids:
            roles = parent_roles or {}
            for pid in parent_ids:
                role = roles.get(pid, None)
                cursor.execute(
                    "INSERT OR IGNORE INTO litter_parents(litter_id, parent_mouse_id, parent_role) VALUES(?,?,?)",
                    (litter_id, pid, role)
                )

        conn.commit()
        return {"success": True, "message": f"Litter '{litter_id}' 已创建。"}
    except Exception as e:
        if conn:
            conn.rollback()
        return {"success": False, "message": f"系统错误：{e}"}
    finally:
        if conn:
            conn.close()


def get_litter(litter_id: str) -> dict | None:
    try:
        conn = _connect()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM litters WHERE litter_id = ?", (litter_id.upper(),))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None
    except Exception:
        return None


def get_litter_parents(litter_id: str) -> list:
    try:
        conn = _connect()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT lp.parent_mouse_id, lp.parent_role, m.sex "
            "FROM litter_parents lp "
            "LEFT JOIN mice m ON lp.parent_mouse_id = m.mouse_id "
            "WHERE lp.litter_id = ?",
            (litter_id.upper(),)
        )
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


def update_breeding_status(litter_id: str, new_status: str, operator: str = None) -> dict:
    stages = get_breeding_stages()
    if new_status not in stages:
        return {"success": False, "message": f"无效状态。可选：{', '.join(stages)}"}
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE litters SET breeding_status = ? WHERE litter_id = ?",
            (new_status, litter_id.upper())
        )
        if cursor.rowcount == 0:
            conn.close()
            return {"success": False, "message": f"找不到 Litter '{litter_id}'。"}
        conn.commit()
        conn.close()
        return {"success": True, "message": f"繁育状态已更新为「{new_status}」。"}
    except Exception as e:
        return {"success": False, "message": f"系统错误：{e}"}


def get_active_litters() -> list:
    """Return all litters not at final breeding stage."""
    stages = get_breeding_stages()
    final = stages[-1] if stages else "离乳"
    try:
        conn = _connect()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM litters WHERE breeding_status != ? OR breeding_status IS NULL ORDER BY created_at DESC",
            (final,)
        )
        rows = [dict(r) for r in cursor.fetchall()]
        conn.close()
        return rows
    except Exception:
        return []


def infer_offspring_genotypes(litter_id: str, operator: str = None) -> dict:
    """
    Auto-infer genotypes for offspring of this litter.
    Only infers when ALL parents carry the same gene AND both are homozygous.
    Marks inferred genotypes with is_inferred=1.
    """
    litter_id = litter_id.upper()
    conn = None
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Get parents
        cursor.execute(
            "SELECT parent_mouse_id FROM litter_parents WHERE litter_id = ?", (litter_id,)
        )
        parent_ids = [r[0] for r in cursor.fetchall()]
        if len(parent_ids) < 2:
            return {"success": False, "message": "需要至少两只亲本才能推断基因型。"}

        # Get genotypes for all parents
        parent_genos = {}
        for pid in parent_ids:
            cursor.execute(
                "SELECT gene_name, zygosity FROM genotypes WHERE mouse_id = ?", (pid,)
            )
            parent_genos[pid] = {r[0]: r[1] for r in cursor.fetchall()}

        # Find genes where ALL parents are homozygous for same zygosity
        all_genes = set()
        for g in parent_genos.values():
            all_genes.update(g.keys())

        inferred = {}
        for gene in all_genes:
            zygo_set = set()
            for pid in parent_ids:
                z = parent_genos[pid].get(gene)
                if z and z in ("纯合", "homozygous"):
                    zygo_set.add(z)
                else:
                    zygo_set = None
                    break
            if zygo_set and len(zygo_set) == 1:
                inferred[gene] = zygo_set.pop()

        if not inferred:
            return {"success": True, "message": "无法确定性推断（亲本基因型不满足全纯合条件）。", "inferred": {}}

        # Get offspring of this litter (alive, not in recycle bin).
        # Detect optional columns to keep query compatible with older DBs.
        cursor.execute("PRAGMA table_info(mice)")
        mcols = {r[1] for r in cursor.fetchall()}
        status_clause = "AND (status = 'Alive' OR status IS NULL)" if 'status' in mcols else ""
        del_clause = "AND deleted_at IS NULL" if 'deleted_at' in mcols else ""
        cursor.execute(
            f"SELECT mouse_id FROM mice WHERE litter_id = ? {status_clause} {del_clause}",
            (litter_id,)
        )
        offspring = [r[0] for r in cursor.fetchall()]

        count = 0
        from datetime import datetime
        now = datetime.now().isoformat()
        for mid in offspring:
            for gene, zygo in inferred.items():
                # Only insert if not already present
                cursor.execute(
                    "SELECT 1 FROM genotypes WHERE mouse_id = ? AND gene_name = ?", (mid, gene)
                )
                if not cursor.fetchone():
                    cursor.execute(
                        "INSERT INTO genotypes(mouse_id, gene_name, zygosity, is_inferred, test_date) VALUES(?,?,?,1,?)",
                        (mid, gene, zygo, now[:10])
                    )
                    count += 1

        conn.commit()
        genes_str = ", ".join(f"{g}({z})" for g, z in inferred.items())
        return {
            "success": True,
            "message": f"已为 {len(offspring)} 只后代推断基因型：{genes_str}，共写入 {count} 条记录。",
            "inferred": inferred
        }
    except Exception as e:
        if conn:
            conn.rollback()
        return {"success": False, "message": f"系统错误：{e}"}
    finally:
        if conn:
            conn.close()
