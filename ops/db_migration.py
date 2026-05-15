import sqlite3
import os
import json
import hashlib

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'mouse_tracker.db')


def _col_exists(cursor, table: str, col: str) -> bool:
    cursor.execute(f"PRAGMA table_info({table})")
    return any(row[1] == col for row in cursor.fetchall())


def _table_exists(cursor, table: str) -> bool:
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
    return cursor.fetchone() is not None


def run_migration() -> dict:
    """
    Idempotent migration: adds all new tables/columns introduced after the
    initial schema. Safe to call on every app startup.
    """
    conn = None
    changes = []
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = OFF")  # allow ALTER TABLE safely

        # ── settings (key-value store) ──────────────────────────────────────
        if not _table_exists(cursor, "settings"):
            cursor.execute("""
                CREATE TABLE settings (
                    key   TEXT PRIMARY KEY,
                    value TEXT,
                    updated_at TEXT
                )
            """)
            _seed_settings(cursor)
            changes.append("created table: settings")

        # ── base tables (cages, mice, genotypes, events, etc.) ─────────────
        if not _table_exists(cursor, "cages"):
            cursor.execute("""
                CREATE TABLE cages (
                    cage_id    TEXT PRIMARY KEY,
                    cage_type  TEXT NOT NULL,
                    setup_date DATE,
                    location   TEXT
                )
            """)
            changes.append("created table: cages")
        if not _table_exists(cursor, "mice"):
            cursor.execute("""
                CREATE TABLE mice (
                    mouse_id     TEXT PRIMARY KEY,
                    litter_id    TEXT NOT NULL,
                    mouse_num    INTEGER,
                    sex          TEXT DEFAULT '未登记',
                    dob          DATE,
                    current_cage TEXT,
                    father_id    TEXT,
                    mother_id    TEXT,
                    source       TEXT,
                    strain       TEXT
                )
            """)
            changes.append("created table: mice")
        if not _table_exists(cursor, "genotypes"):
            cursor.execute("""
                CREATE TABLE genotypes (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    mouse_id  TEXT NOT NULL,
                    gene_name TEXT NOT NULL,
                    zygosity  TEXT,
                    test_date DATE,
                    FOREIGN KEY (mouse_id) REFERENCES mice(mouse_id) ON DELETE CASCADE
                )
            """)
            changes.append("created table: genotypes")
        if not _table_exists(cursor, "events"):
            cursor.execute("""
                CREATE TABLE events (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    mouse_id       TEXT NOT NULL,
                    date           DATE NOT NULL,
                    event_category TEXT NOT NULL,
                    details        TEXT,
                    FOREIGN KEY (mouse_id) REFERENCES mice(mouse_id) ON DELETE CASCADE
                )
            """)
            changes.append("created table: events")
        if not _table_exists(cursor, "surgeries"):
            cursor.execute("""
                CREATE TABLE surgeries (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    mouse_id      TEXT NOT NULL,
                    date          DATE NOT NULL,
                    surgery_type  TEXT NOT NULL,
                    implant_type  TEXT,
                    virus_type    TEXT,
                    brain_region  TEXT,
                    coordinates   TEXT,
                    target        TEXT,
                    volume_titer  TEXT,
                    FOREIGN KEY (mouse_id) REFERENCES mice(mouse_id) ON DELETE CASCADE
                )
            """)
            changes.append("created table: surgeries")
        if not _table_exists(cursor, "experiments"):
            cursor.execute("""
                CREATE TABLE experiments (
                    exp_id   TEXT PRIMARY KEY,
                    exp_type TEXT NOT NULL,
                    date     DATE NOT NULL,
                    details  TEXT
                )
            """)
            changes.append("created table: experiments")
        if not _table_exists(cursor, "experiment_participants"):
            cursor.execute("""
                CREATE TABLE experiment_participants (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    exp_id    TEXT NOT NULL,
                    mouse_id  TEXT NOT NULL,
                    role      TEXT,
                    FOREIGN KEY (exp_id)   REFERENCES experiments(exp_id) ON DELETE CASCADE,
                    FOREIGN KEY (mouse_id) REFERENCES mice(mouse_id) ON DELETE CASCADE
                )
            """)
            changes.append("created table: experiment_participants")

        # ── mouse_labels ───────────────────────────────────────────────────
        if not _table_exists(cursor, "mouse_labels"):
            cursor.execute("""
                CREATE TABLE mouse_labels (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    mouse_id     TEXT NOT NULL,
                    label_type   TEXT NOT NULL,
                    label_value  TEXT NOT NULL,
                    date_applied DATE,
                    operator     TEXT,
                    FOREIGN KEY (mouse_id) REFERENCES mice(mouse_id) ON DELETE CASCADE
                )
            """)
            changes.append("created table: mouse_labels")

        # ── todo_items ─────────────────────────────────────────────────────
        if not _table_exists(cursor, "todo_items"):
            cursor.execute("""
                CREATE TABLE todo_items (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    title        TEXT NOT NULL,
                    due_date     DATE,
                    linked_mice  TEXT DEFAULT '[]',
                    exp_id       TEXT,
                    done         INTEGER DEFAULT 0,
                    snoozed_until DATE,
                    dismissed_at  TEXT,
                    created_at   TEXT,
                    created_by   TEXT
                )
            """)
            changes.append("created table: todo_items")

        # ── users ──────────────────────────────────────────────────────────
        if not _table_exists(cursor, "users"):
            cursor.execute("""
                CREATE TABLE users (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    username      TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    role          TEXT NOT NULL DEFAULT 'user',
                    display_name  TEXT,
                    group_name    TEXT,
                    active        INTEGER DEFAULT 1,
                    created_at    TEXT
                )
            """)
            _seed_default_admin(cursor)
            changes.append("created table: users (default admin seeded)")

        # ── soft-delete columns on mice ────────────────────────────────────
        for col in ("deleted_at", "deleted_by", "status"):
            if not _col_exists(cursor, "mice", col):
                if col == "status":
                    cursor.execute("ALTER TABLE mice ADD COLUMN status TEXT DEFAULT 'Alive'")
                else:
                    cursor.execute(f"ALTER TABLE mice ADD COLUMN {col} TEXT")
                changes.append(f"mice: added column {col}")

        # ── soft-delete columns on cages ───────────────────────────────────
        for col in ("deleted_at", "deleted_by"):
            if not _col_exists(cursor, "cages", col):
                cursor.execute(f"ALTER TABLE cages ADD COLUMN {col} TEXT")
                changes.append(f"cages: added column {col}")

        # ── operator column on events / surgeries / experiments ────────────
        for table in ("events", "surgeries", "experiments"):
            if _table_exists(cursor, table) and not _col_exists(cursor, table, "operator"):
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN operator TEXT")
                changes.append(f"{table}: added column operator")

        # ── users.display_pref ─────────────────────────────────────────────
        if _table_exists(cursor, "users") and not _col_exists(cursor, "users", "display_pref"):
            cursor.execute("ALTER TABLE users ADD COLUMN display_pref TEXT DEFAULT 'auto'")
            changes.append("users: added column display_pref")

        # ── users login-lockout columns ────────────────────────────────────
        # Persists rate-limit state across browser tabs / restarts so it can't be
        # bypassed by clearing session_state. Schema:
        #   fail_count        INTEGER DEFAULT 0   — consecutive failed attempts
        #   lock_until        TEXT                — ISO timestamp; NULL when unlocked
        #   last_attempt_at   TEXT                — ISO timestamp of most recent attempt
        #   last_login_at     TEXT                — ISO timestamp of last successful login
        for col, ddl in (
            ("fail_count",      "ALTER TABLE users ADD COLUMN fail_count INTEGER DEFAULT 0"),
            ("lock_until",      "ALTER TABLE users ADD COLUMN lock_until TEXT"),
            ("last_attempt_at", "ALTER TABLE users ADD COLUMN last_attempt_at TEXT"),
            ("last_login_at",   "ALTER TABLE users ADD COLUMN last_login_at TEXT"),
        ):
            if _table_exists(cursor, "users") and not _col_exists(cursor, "users", col):
                cursor.execute(ddl)
                changes.append(f"users: added column {col}")

        # ── genotypes.is_inferred ──────────────────────────────────────────
        if _table_exists(cursor, "genotypes") and not _col_exists(cursor, "genotypes", "is_inferred"):
            cursor.execute("ALTER TABLE genotypes ADD COLUMN is_inferred INTEGER DEFAULT 0")
            changes.append("genotypes: added column is_inferred")

        # ── litters ────────────────────────────────────────────────────────
        if not _table_exists(cursor, "litters"):
            cursor.execute("""
                CREATE TABLE litters (
                    litter_id        TEXT PRIMARY KEY,
                    cage_id          TEXT,
                    dob              DATE,
                    breeding_status  TEXT DEFAULT '合笼',
                    notes            TEXT,
                    created_at       TEXT,
                    created_by       TEXT
                )
            """)
            changes.append("created table: litters")

        # ── litter_parents ─────────────────────────────────────────────────
        if not _table_exists(cursor, "litter_parents"):
            cursor.execute("""
                CREATE TABLE litter_parents (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    litter_id       TEXT NOT NULL,
                    parent_mouse_id TEXT NOT NULL,
                    parent_role     TEXT,
                    UNIQUE(litter_id, parent_mouse_id)
                )
            """)
            changes.append("created table: litter_parents")

        # ── backup_log ─────────────────────────────────────────────────────
        if not _table_exists(cursor, "backup_log"):
            cursor.execute("""
                CREATE TABLE backup_log (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    action    TEXT NOT NULL,
                    operator  TEXT,
                    timestamp TEXT,
                    notes     TEXT
                )
            """)
            changes.append("created table: backup_log")

        # ── audit_logs ─────────────────────────────────────────────────────
        # System-level audit trail for user/account/admin actions. This is
        # SEPARATE from the events table (which is mouse-centric) so that:
        #   - non-mouse actions (login, password change, settings edit, backup,
        #     user CRUD, recycle-bin purge) have a place to live;
        #   - the trail cannot be tampered with by display_name renames.
        if not _table_exists(cursor, "audit_logs"):
            cursor.execute("""
                CREATE TABLE audit_logs (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    actor     TEXT,
                    action    TEXT NOT NULL,
                    target    TEXT,
                    success   INTEGER DEFAULT 1,
                    detail    TEXT
                )
            """)
            cursor.execute("CREATE INDEX idx_audit_logs_ts ON audit_logs(timestamp)")
            cursor.execute("CREATE INDEX idx_audit_logs_actor ON audit_logs(actor)")
            cursor.execute("CREATE INDEX idx_audit_logs_action ON audit_logs(action)")
            changes.append("created table: audit_logs")

        # ── ensure new settings defaults ───────────────────────────────────
        _ensure_settings_defaults(cursor)

        cursor.execute("PRAGMA foreign_keys = ON")
        conn.commit()
        return {"success": True, "changes": changes,
                "message": f"Migration complete. {len(changes)} change(s) applied."}

    except Exception as e:
        if conn:
            conn.rollback()
        return {"success": False, "changes": changes, "message": f"Migration error: {e}"}
    finally:
        if conn:
            conn.close()


def _seed_settings(cursor):
    defaults = {
        "wean_age_days": "21",
        "mate_check_days": "21",
        "custom_treatment_categories": "[]",
        "snooze_days": "5",
        "autocomplete_drug": "[]",
        "autocomplete_dose": "[]",
        "autocomplete_notes": "[]",
    }
    from datetime import datetime
    now = datetime.now().isoformat()
    for k, v in defaults.items():
        cursor.execute(
            "INSERT OR IGNORE INTO settings(key, value, updated_at) VALUES(?,?,?)",
            (k, v, now)
        )


def _ensure_settings_defaults(cursor):
    """Add any new default settings that may not exist in older DBs."""
    from datetime import datetime
    new_defaults = {
        "breeding_stages": '["合笼", "取出父亲", "确认怀孕", "产仔", "离乳"]',
        "lab_name":        "",
    }
    now = datetime.now().isoformat()
    for k, v in new_defaults.items():
        cursor.execute(
            "INSERT OR IGNORE INTO settings(key, value, updated_at) VALUES(?,?,?)",
            (k, v, now)
        )


def _seed_default_admin(cursor):
    from datetime import datetime
    pw_hash = hashlib.sha256("admin123".encode()).hexdigest()
    cursor.execute(
        "INSERT OR IGNORE INTO users(username, password_hash, role, display_name, active, created_at) "
        "VALUES(?,?,?,?,?,?)",
        ("admin", pw_hash, "super_admin", "管理员", 1, datetime.now().isoformat())
    )
