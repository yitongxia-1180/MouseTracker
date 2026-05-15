# MouseTracker

A lightweight, single-file SQLite + Streamlit lifecycle management system for
neuroscience laboratory mouse colonies. Built as a friendlier replacement for
shared Excel sheets: every mouse, cage, surgery, experiment and operator
action is tracked in one auditable place.

中文用户请直接看 [中文说明](#中文说明)。

---

## Features

- 🐭 **Colony management** — cages, mice, transfers, batch registration, soft delete + recycle bin
- 📖 **Per-mouse chronicle** — full timeline of births, transfers, surgeries, experiments, treatments and death
- 🧬 **Genotype tracking** — manual entry plus auto-inference from fully-homozygous parents
- 🍼 **Breeding workflow** — track each litter through configurable stages (合笼 → 确认怀孕 → 产仔 → 离乳)
- 🔪 **Surgery / 🔬 experiment logs** — flexible JSON detail fields, multi-mouse experiments
- 💉 **Daily procedures** — IP injections, blood draws, toe clips, weighings, etc., with autocomplete
- 🏷️ **Multi-label IDs** — ear tags, toe-clip codes, tattoos, chips, plus per-user display preference
- ⚡ **Quick command DSL** — single-line commands like `move YTAA-1 to BR001` or `mate YTAA-1 x YTBB-2 to BR001`
- 🌐 **Global search** across mice, cages, events, genotypes
- 📊 **Stats dashboard** — alive count, sex ratio, gene distribution, monthly trend
- 👥 **Multi-user** with three roles (user / admin / super_admin), self-registration with admin approval
- 🛡️ **Audit log** — separate trail for account/system actions (login, password change, settings, backup, recycle-bin purge…)
- 🔒 **Login lockout** — 5 failures locks the account for 60 s, persisted in DB so it can't be bypassed by clearing browser state
- 💾 **One-click backup** — super_admin downloads a copy of the SQLite DB

## Requirements

- Windows 10 / 11 (the helper BAT files target Windows; the Python code itself is OS-agnostic)
- Python 3.10 or newer, on PATH (during install, tick "Add python.exe to PATH")
- Internet connection on first run, for `pip install`

## Quick start

1. Download or `git clone` this repository.
2. **Double-click `Run.bat`** (do NOT right-click → "Run as administrator").
3. The first run will:
   - create a `.venv/` virtual environment,
   - install dependencies (5–10 minutes, one time only),
   - create `mouse_tracker.db`,
   - seed a default super_admin account (`admin` / `admin123`),
   - launch Streamlit at <http://localhost:8501>.
4. Open <http://localhost:8501> in your browser, log in as `admin / admin123`,
   **immediately change the password**, then set your lab name when prompted.

## Other launchers

| Script | Purpose |
|---|---|
| `Run.bat` | Normal mode, listens on `localhost` only — safest default |
| `Run_LAN.bat` | Listens on `0.0.0.0:8501` so other machines on your LAN can connect |
| `RunTestMode.bat` | LAN mode + auto-approves every new registration every 3 s. **Testing only** — do not leave running |
| `AddFirewallRule.bat` | One-time, self-elevates: opens TCP 8501 inbound on Windows Firewall |
| `RemoveFirewallRule.bat` | One-time, self-elevates: removes that rule |
| `EnableAutostart.bat` / `DisableAutostart.bat` | Add / remove a Run.bat shortcut in the user Startup folder |

## Security notes

- **Change `admin / admin123` before exposing the app to anyone else.** Default
  credentials are convenience for first boot, not a security policy.
- Passwords are hashed with unsalted SHA-256. This is acceptable for a
  trusted-LAN deployment but should **not** be used for an internet-facing
  install. Rotate passwords through the UI, not by editing the DB.
- LAN mode (`Run_LAN.bat`) binds to all interfaces; combined with
  `AddFirewallRule.bat` this makes the server reachable from anywhere on the
  same Wi-Fi/Ethernet segment. Treat that as a multi-user installation.
- Test mode (`RunTestMode.bat`) auto-approves all registrations and writes a
  marked audit entry (`actor=system:test_mode`, `action=user_auto_approve`).
  Never leave it running on an untrusted network.

## Project layout

```
MouseTracker/
├── app.py                       # Main entry / dashboard
├── requirements.txt
├── ops/                         # Pure Python backend functions
│   ├── add_cage.py              register_new_mouse.py    update_mouse_info.py
│   ├── add_genotype.py          log_surgery.py           log_event.py
│   ├── log_experiment.py        log_death.py             log_treatment.py
│   ├── transfer_mouse.py        get_mouse_history.py     get_inventory.py
│   ├── manage_users.py          manage_settings.py       manage_todos.py
│   ├── manage_litters.py        manage_labels.py         manage_display_id.py
│   ├── audit_log.py             check_db.py              db_migration.py
├── utils/
│   ├── auth.py                  # Login / lockout / sidebar
│   └── command_parser.py        # Quick-command DSL
├── pages/                       # Streamlit multi-page UI
│   ├── 1_🐁_笼位管理.py         2_📖_小鼠档案.py        3_⚡_快捷指令.py
│   ├── 4_🔬_实验管理.py         5_🔪_手术管理.py        6_💉_处置登记.py
│   ├── 7_⚙️_设置与待办.py       8_📊_统计看板.py        9_🔍_审计日志.py
│   └── 10_📚_说明书.py          11_🌐_全局搜索.py
├── _test_mode_helper.py         # Used only by RunTestMode.bat
├── Run.bat / Run_LAN.bat / RunTestMode.bat
├── AddFirewallRule.bat / RemoveFirewallRule.bat
├── EnableAutostart.bat / DisableAutostart.bat
├── LICENSE
└── README.md
```

### Architecture conventions

- **All SQL lives in `ops/`.** Pages and `utils/` never write SQL except in
  thin read-only views. This keeps the schema knowable in one place.
- **All write functions return `{"success": bool, "message": str, ...}`.**
  UI code dispatches on `success`.
- **Multi-row / multi-table writes are wrapped in `BEGIN TRANSACTION`.** Foreign
  keys are enabled with `PRAGMA foreign_keys = ON` before any write.
- **String IDs are normalised at the boundary**: `mouse_id`, `cage_id`,
  `litter_id` are `.upper().strip()`-ed before they touch SQL.
- **JSON-flexible fields** (`events.details`, `experiments.details`) use
  `json.dumps(..., ensure_ascii=False)` so Chinese is preserved.
- **Idempotent migrations**: `ops/db_migration.run_migration()` brings any
  older DB up to current schema and is safe to call on every boot.

### Note on filenames

Page files are named with emoji on purpose — Streamlit derives the sidebar
label from the filename. If you clone this repo on a system that mishandles
non-ASCII filenames (some old Windows git clients, certain ZIP tools), make
sure your tools are UTF-8 aware before complaining about "missing" pages.

## Contributing

Bug reports and small fixes are welcome via issues / PRs. For larger features,
please open an issue first to discuss the design — this is intended to stay a
single-deployment LIMS, not a generic platform.

## License

MIT — see [LICENSE](LICENSE).

---

# 中文说明

## 简介

MouseTracker 是一套面向神经生物学实验室的轻量级小鼠生命周期管理系统，
基于 SQLite + Streamlit，整套系统就是一个文件夹。
设计目标是替代实验室共享 Excel：每只鼠、每个笼、每次手术、每个实验
和每个操作者的动作都被记录在一个可审计的地方。

## 主要功能

- 🐭 笼位与小鼠管理（批量登记、转笼、软删除回收站）
- 📖 每只鼠的完整编年史（出生、转笼、手术、实验、日常处置、死亡）
- 🧬 基因型录入与亲本全纯合时的自动推断
- 🍼 繁育跟踪（合笼 → 确认怀孕 → 产仔 → 离乳，可自定义阶段）
- 🔪 手术记录 / 🔬 多鼠实验记录（弹性 JSON 字段）
- 💉 日常处置登记（注射、取血、剪脚趾、称重，带自动补全）
- 🏷️ 多种标签编号（耳标、剪趾、纹身、芯片）
- ⚡ 快捷指令（一行 `move YTAA-1 to BR001` 或 `mate YTAA-1 x YTBB-2 to BR001`）
- 🌐 全局搜索（鼠号 / 笼号 / 事件 / 基因名）
- 📊 统计看板（活体数、性别比、基因分布、月度趋势）
- 👥 三级账号体系（user / admin / super_admin），支持注册申请 + 管理员审核
- 🛡️ 系统审计日志（登录、改密、设置变更、备份、回收站清理 …）
- 🔒 登录锁定（5 次失败锁 60 秒，持久化到数据库，清浏览器状态绕不过）
- 💾 超级管理员一键下载数据库备份

## 系统要求

- Windows 10 / 11（BAT 启动脚本是 Windows 专用；Python 代码本身跨平台）
- Python 3.10 或以上（安装时勾选 "Add python.exe to PATH"）
- 首次启动需联网下载依赖

## 快速开始

1. 下载或 `git clone` 本仓库
2. **双击 `Run.bat`**（不要右键以管理员身份运行）
3. 首次启动会自动：
   - 创建 `.venv/` 虚拟环境
   - 安装依赖（5–10 分钟，仅第一次）
   - 创建 `mouse_tracker.db`
   - 种入默认超级管理员（`admin` / `admin123`）
   - 在 <http://localhost:8501> 启动 Streamlit
4. 浏览器访问 <http://localhost:8501>，用 `admin / admin123` 登录，
   **立刻改密码**，并按提示填写实验室名称

## 其它启动脚本

| 脚本 | 用途 |
|---|---|
| `Run.bat` | 默认模式，仅本机可访问（最安全） |
| `Run_LAN.bat` | 监听 `0.0.0.0:8501`，同局域网其它机器可访问 |
| `RunTestMode.bat` | LAN 模式 + 自动审批所有新注册（仅测试用） |
| `AddFirewallRule.bat` | 一次性，自动 UAC，开放 8501 入站防火墙 |
| `RemoveFirewallRule.bat` | 一次性，自动 UAC，撤销该规则 |
| `EnableAutostart.bat` / `DisableAutostart.bat` | 添加 / 移除开机自启快捷方式 |

## 安全注意

- **任何时候在让别人访问之前，先把 `admin / admin123` 改掉。** 默认账号
  只是为了首次启动方便，不是安全策略。
- 密码用 SHA-256（无 salt）哈希。对于"信任局域网 + 单实验室部署"足够，
  **不要**用于公网部署。
- LAN 模式 + 防火墙打开后，同网段任何人都能访问；这相当于多用户部署。
- 测试模式 (`RunTestMode.bat`) 会自动通过所有注册申请，并写一条带
  `actor=system:test_mode` 标记的审计记录。**不要长期运行**。

## License

MIT — 见 [LICENSE](LICENSE)。
