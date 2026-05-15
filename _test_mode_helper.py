"""
Test-mode helper. NOT used in production.

Launches Streamlit AND a background loop that auto-approves any pending
user registrations every few seconds. Both die when this process exits
(window close, Ctrl+C). No existing source files are modified.

Triggered by RunTestMode.bat.
"""
import os
import sys
import sqlite3
import subprocess
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, 'mouse_tracker.db')
POLL_INTERVAL = 3  # seconds

# Make ops/ importable so we can write audit log entries
sys.path.insert(0, HERE)
try:
    from ops import audit_log as _audit
except Exception:
    _audit = None

# A clearly-distinguishable actor name + action so manual approvals
# can never be confused with test-mode auto-approvals when reviewing
# the audit log later.
AUTO_ACTOR  = 'system:test_mode'
AUTO_ACTION = 'user_auto_approve'

_stop = threading.Event()


def auto_approve_loop():
    print(f'[TEST MODE] Auto-approval poll every {POLL_INTERVAL}s. '
          f'Pending users will be flipped to active=1 automatically.')
    while not _stop.is_set():
        try:
            conn = sqlite3.connect(DB_PATH)
            cur = conn.cursor()
            cur.execute(
                "SELECT username FROM users WHERE active = 0"
            )
            pending = [r[0] for r in cur.fetchall()]
            if pending:
                cur.execute("UPDATE users SET active = 1 WHERE active = 0")
                conn.commit()
                print(f'[TEST MODE] Auto-approved {len(pending)} '
                      f'account(s): {", ".join(pending)}')
                # Write one audit entry per approved user so the trail is
                # filterable by username. Marked automated=true so a reviewer
                # can tell at a glance these were not human decisions.
                if _audit is not None:
                    for uname in pending:
                        _audit.write(
                            actor=AUTO_ACTOR,
                            action=AUTO_ACTION,
                            target=uname,
                            success=True,
                            detail={'automated': True,
                                    'source': 'RunTestMode.bat',
                                    'poll_interval_s': POLL_INTERVAL},
                        )
            conn.close()
        except Exception as e:
            print(f'[TEST MODE] poll error: {e}')
        _stop.wait(POLL_INTERVAL)


def main():
    t = threading.Thread(target=auto_approve_loop, daemon=True)
    t.start()

    cmd = [
        sys.executable, '-m', 'streamlit', 'run', 'app.py',
        '--server.address=0.0.0.0',
        '--server.port=8501',
        '--server.headless=true',
        '--browser.gatherUsageStats=false',
    ]
    proc = subprocess.Popen(cmd, cwd=HERE)
    try:
        proc.wait()
    except KeyboardInterrupt:
        pass
    finally:
        _stop.set()
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


if __name__ == '__main__':
    main()
