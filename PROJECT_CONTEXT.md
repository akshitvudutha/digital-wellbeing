# Notch — Project Context & Engineering Architecture Guide

**Version Baseline:** Notch v3.6.4 (Post-Batch 1 Telemetry Removal / v3.7.0 Planning)  
**Repository:** `d:\Projects\Digital Wellbeing`  
**Primary Platforms:** Windows 10 & 11 (64-bit Desktop) · Next.js 15+ (Web Platform)  

---

## 1. System Architecture & Folder Structure

Notch is a dual-platform project comprising a native Windows desktop digital wellbeing system and an independent Next.js marketing and distribution website.

```text
Digital Wellbeing/
├── core/                   # Application-wide constants, logging, and versioning
│   ├── constants.py        # Central Enums (AppCategory), APP_VERSION, APP_NAME
│   ├── logger.py           # Rotating file logger and console formatting
│   └── version.py          # Dynamic frozen vs source version resolver
├── database/               # Crash-safe SQLite persistence layer
│   ├── models.py           # Domain dataclasses (AppSession, DailyStat, StudySubject, etc.)
│   ├── schema.py           # DDL, indexes, default settings, and idempotent migrations
│   └── repository.py       # Thread-safe DAO with per-thread cursors and write locks
├── tracker/                # Background Windows activity monitoring engine
│   ├── foreground.py       # Active window polling via Win32 (GetForegroundWindow)
│   ├── browser_domain.py   # Active browser tab domain extraction via UIAutomation
│   ├── idle.py             # User inactivity detection via Win32 GetLastInputInfo
│   ├── media.py            # WinRT media playback state observer
│   ├── sleepguard.py       # Inactivity timeout state machine and power action trigger
│   ├── categorizer.py      # App and domain categorization rules (Programming, Social, etc.)
│   └── manager.py          # Core tracking coordinator and 10s local DB duration heartbeat
├── protection/             # Wellbeing enforcement and attention protection
│   ├── focus_manager.py    # Focus Mode engine, allowlist/blocklist scans, suppression
│   ├── website_blocker.py  # Hosts-file DNS sinkholing with atomic block delimiters
│   ├── app_locker.py       # Launch interception, locked-app registry, and access grants
│   ├── windows_hello.py    # Native WinRT UserConsentVerifier biometric bridge
│   ├── pin.py              # PBKDF2/SHA-256 PIN hashing, verification, and rate limiting
│   ├── limits.py           # Application daily time limits and enforcement rules
│   ├── timer.py            # Active usage accumulation engine for applications
│   ├── website_limits.py   # Domain daily time limits and wildcard rules
│   ├── website_timer.py    # Active usage accumulation engine for web domains
│   ├── deep_work.py        # Pomodoro finite state machine (Work -> Break -> Work)
│   └── focus_scheduler.py  # Recurring time-of-day focus schedule manager
├── analytics/              # Historical aggregation and metric calculation
│   ├── engine.py           # Day/Week/Month rollups, trends, and category distribution
│   ├── weekly_report.py    # Automated weekly productivity digests and delta metrics
│   └── report_exporter.py  # Local Markdown and standalone HTML report exporter
├── notifications/          # Native Windows toast notifications
│   └── notifier.py         # WinRT toast delivery with fallback plyer support
├── settings/               # Persistent application preferences
│   └── manager.py          # Settings facade wrapping the SQLite settings table
├── ui/                     # PySide6 desktop presentation layer
│   ├── app.py              # QApplication lifecycle, single-instance socket, tray icon
│   ├── main_window.py      # Primary application window, navigation sidebar, page router
│   ├── theme.py            # ThemeManager, palette tokens, dynamic icon rendering
│   ├── pages/              # Screen views (dashboard, activity, wellbeing, student, etc.)
│   └── widgets/            # Reusable UI cards, charts, dialogs, and controls
├── utils/                  # Operating system utilities
│   ├── updater.py          # GitHub Releases updater with SHA-256 verification
│   ├── shutdown.py         # Power action execution (lock, sleep, hibernate, shutdown)
│   ├── elevate.py          # UAC elevation wrapper for hosts-file modification
│   └── autostart.py        # Windows Startup registry management
├── website/                # Independent Next.js 15+ marketing & distribution web app
│   ├── src/app/            # App Router pages and API routes (/api/download, /api/stats)
│   ├── src/components/     # Interactive UI widgets, navbar, footer, capability canvas
│   └── src/config/         # Web configuration (siteConfig, download pointers)
├── tests/                  # Headless automated pytest suite (431+ tests)
├── scripts/                # Developer automation (packaging, media, UI capture)
├── installer/              # Inno Setup installer script (DigitalWellbeing.iss)
└── main.py                 # Application runtime entry point
```

### Architectural Boundary Rules
1. **Zero Direct SQL in UI:** Presentation components in `ui/` must never construct raw SQL queries; all data access flows through `Repository`.
2. **Zero Win32 API in Presentation:** Win32 API calls (`win32gui`, `ctypes`, `win32process`) belong strictly in `tracker/`, `protection/`, or `utils/`.
3. **Thread Safety & Signals:** Background threads in `tracker/` communicate with Qt GUI components exclusively via Qt signals or thread-safe callbacks.
4. **Platform Isolation:** Python desktop code and Next.js website code remain strictly separated.

---

## 2. Core Features & Internal Mechanics

### 2.1 Window and Activity Tracking (`tracker/`)
- **Active Window Polling:** `ForegroundTracker` polls the OS active window every 1.0 second using `win32gui.GetForegroundWindow()`. It extracts process name, full executable path, and window title using `win32process.GetWindowThreadProcessId()` and `psutil.Process()`.
- **Browser URL Extraction:** `BrowserDomainTracker` queries Windows UIAutomation (`comtypes.client` / `UIAutomationClient`) to locate the address bar edit control for supported browsers (Chrome, Edge, Brave, Firefox, Opera, Vivaldi). It extracts the raw URL and strips it down to its registrable domain (e.g., `github.com`), ignoring search query strings and path parameters.
- **Idle Detection:** `IdleTracker` calls `ctypes.windll.user32.GetLastInputInfo()`. When the duration since the user's last keyboard/mouse event exceeds the configured threshold (default: 300 seconds), usage tracking automatically pauses, marking the elapsed period as idle time rather than active screen time.
- **Local Database Heartbeat:** Every 10.0 seconds, `TrackingManager._maybe_heartbeat()` updates `duration_s` and `end_time` of the currently active session in SQLite. This ensures that in the event of a sudden OS crash, blue screen, or power outage, historical records are preserved up to the last 10 seconds.

### 2.2 Focus Mode & Enforcement Architecture (`protection/`)
- **Allowlist vs. Blocklist Modes:**
  - *Allowlist Modes (`study`, `work`, `movie`, `deep`, `exam_prep`, `revision`):* Only recognized productive apps on the allowlist are permitted. Any distracting user-facing interactive window is intercepted.
  - *Blocklist Mode (`custom`):* All applications are allowed by default except those explicitly placed on the user's blocklist.
- **Root-Process Resolution (`resolve_root_application`):**
  - *Why it exists:* Modern Windows applications (Chrome, Discord, VS Code, Steam, Spotify, Slack) run complex multi-process trees. If Focus Mode evaluates only the child process ID of the focused window, it might inspect an unlisted renderer or helper process (e.g., `crashpad_handler.exe`, `DiscordCrashHandler.exe`, `code --type=renderer`).
  - *How it works:* When an unallowed process is encountered, `resolve_root_application()` traverses up the Windows process parent tree using `psutil.Process(pid).parent()`. It identifies the true root interactive executable (e.g., `Discord.exe` or `Spotify.exe`) and issues the block action to the root container. This avoids leaving orphaned child processes, killing critical language server daemons, or failing to close multi-window apps.
- **Protected Process Lists (`SYSTEM_SAFE`):**
  - *Why it exists:* Terminating or blocking Windows core components causes blue screens, explorer shell restarts, or unrecoverable lockouts.
  - *Enforced Safe List:* `explorer.exe`, `dwm.exe`, `csrss.exe`, `lsass.exe`, `services.exe`, `winlogon.exe`, `svchost.exe`, `taskmgr.exe`, and `DigitalWellbeing.exe` can NEVER be locked, minimized, or killed, regardless of user settings.
- **Hosts-File DNS Sinkholing (`WebsiteBlocker`):**
  - Operates by mapping blocked domains to `127.0.0.1` and `::1` inside `C:\Windows\System32\drivers\etc\hosts`.
  - Blocks are enclosed inside strict delimiting comments:
    ```text
    # BEGIN DIGITAL WELLBEING BLOCK
    127.0.0.1 instagram.com
    ::1 instagram.com
    # END DIGITAL WELLBEING BLOCK
    ```
  - When focus ends or the app starts, `cleanup_orphaned_blocks()` parses the file and cleanly restores user hosts entries without corrupting custom network mappings.
  - Hosts file writes are performed via a UAC-elevated helper script (`main.py --elevated-helper`), ensuring the main desktop application never runs with administrator privileges.

### 2.3 App Locker & Windows Hello (`protection/app_locker.py`, `windows_hello.py`)
- **Native Biometrics:** Uses WinRT `Windows.Security.Credentials.UI.UserConsentVerifier` to authenticate users via fingerprint, facial recognition, or Windows PIN.
- **Asynchronous UI Thread Bridge:** Biometric availability checks and verification requests run in an asynchronous `QThread` bridge (`WindowsHelloAuth`). This guarantees the main PySide6 UI thread never stutters or hangs during OS biometric hardware initialization.
- **Topmost Priority Dropping:** When the native Windows Hello dialog appears, the Notch unlock window temporarily drops its `WindowStaysOnTopHint` flag. This prevents the application from obscuring the native Windows credential prompt.
- **In-Memory Grants:** Temporary access grants (e.g., 5 minutes, 15 minutes, or Until App Closes) are stored purely in-memory in `AppLockerManager`. They are discarded immediately upon application termination or system reboot for maximum security.

### 2.4 Deep Work Engine (`protection/deep_work.py`)
- **Pomodoro State Machine:** Manages states `IDLE` -> `WORK` -> `SHORT_BREAK` -> `LONG_BREAK` -> `COMPLETED`.
- **Monotonic Timing Precision:** Phase deadlines are calculated using Python's `time.monotonic()`. Delayed UI callbacks or operating system sleep intervals cannot cause timers to drift or artificially lengthen work periods.
- **Strict Safety Constraint:** Deep Work controllers are strictly prohibited from invoking system sleep, lock, or shutdown actions.

### 2.5 SleepGuard (`tracker/sleepguard.py`)
- Monitors continuous user inactivity. When idle seconds exceed the configured threshold, it triggers a non-blocking `ShutdownCountdownDialog`.
- **Media Playback Awareness:** Interfaces with the Windows 10/11 WinRT `GlobalSystemMediaTransportControlsSessionManager` to detect active video or audio playback. If media is actively playing (e.g., full-screen video, meeting, or music), SleepGuard suppresses power actions to prevent interrupting the user.

### 2.6 Local Storage & Database Migrations (`database/`)
- **Crash-Safe SQLite:** Configured with `PRAGMA journal_mode=WAL` and `PRAGMA foreign_keys=ON`.
- **Idempotent Migrations:** Database migrations in `database/schema.py` (`MIGRATIONS`) and table creation statements (`ALL_DDL`) use `CREATE TABLE IF NOT EXISTS` and table alter inspections. Migrations execute automatically on first launch and never delete existing historical records.

---

## 3. Privacy, Network, and Telemetry Architecture

### 3.1 100% Offline & Zero-Telemetry Policy
- **No Cloud Telemetry:** Notch collects zero analytics, zero usage telemetry, and zero heartbeats.
- **No User Account:** The software requires no login, email, license key, or cloud account.
- **Outbound Network Scope:**
  The **only** component in the desktop codebase that initiates outbound network traffic is the optional updater (`utils/updater.py`):
  - **Target:** `https://api.github.com/repos/akshitvudutha/digital-wellbeing/releases/latest`
  - **Trigger:** When user has enabled "Automatic Update Checks" in Settings (or clicks "Check for Updates" manually).
  - **Data Sent:** Standard HTTP headers only (`User-Agent: Notch-Updater/<version>`, `Accept: application/vnd.github+json`). **Zero** screen time, application names, window titles, URLs, or personal data are transmitted.

---

## 4. Known Bugs, Edge Cases & Limitations

1. **Hosts File UAC Elevation:** Modifying the Windows hosts file requires administrative elevation. If the user cancels the Windows UAC elevation prompt, website blocking cannot be activated, and Notch logs a warning while maintaining application-level focus blocking.
2. **UIAutomation Browser Latency:** Extracting active URLs depends on the Windows UIAutomation accessibility tree. In heavily loaded systems or with non-standard browser forks, address bar resolution can take up to 200–300 ms.
3. **Multi-Monitor DWM Window Enumeration:** Windows that are minimized to tray or virtual desktops sometimes report non-zero window rectangles under older Win32 APIs; `resolve_root_application()` filters these by checking `IsWindowVisible()` and process ownership.
4. **Single-Instance Mutex on Crash:** Single-instance enforcement uses a local named pipe (`QLocalServer` / `AkshitVudutha.DigitalWellbeing.SingleInstance.Mutex`). If the process is terminated forcefully via Task Manager, the pipe is cleaned up automatically on the next startup attempt.

---

## 5. Development, Build & Release Conventions

### 5.1 Zero Root Pollution Rule
- **Canonical project root files only:** `main.py`, `build.py`, `digital_wellbeing.spec`, `app.manifest`, `file_version_info.txt`, `version.json`, `requirements.txt`, `pytest.ini`, `vercel.json`, `.gitignore`, `README.md`, `LICENSE`, `CHANGELOG.md`, `CONTRIBUTING.md`, `AGENTS.md`, `PROJECT_CONTEXT.md`, and `Logo`.
- All tests belong in `tests/`. Non-runtime developer scripts belong in `scripts/`. Scratch experimentation belongs in `scratch/` (untracked).

### 5.2 Automated Testing Standards
- Test suite is executed via: `pytest -q tests`.
- Tests run headless using the session-scoped `qapp` fixture in `tests/conftest.py`.
- Tests use `monkeypatch` to redirect `DW_DB_PATH` to isolated temporary directories (`tmp_path`) to ensure zero impact on user databases.

### 5.3 Packaging & Installer Build Pipeline
1. Run `python build.py` from repository root.
2. `build.py` synchronizes version info from `version.json` into `file_version_info.txt` and `app.manifest`.
3. Runs PyInstaller (`digital_wellbeing.spec`) producing `dist\DigitalWellbeing\DigitalWellbeing.exe`.
4. Runs Inno Setup compiler (`ISCC.exe`) targeting `installer\DigitalWellbeing.iss`, producing `dist\NotchSetup-<version>.exe`.
5. Calculates SHA-256 checksum into companion `.sha256` file.

### 5.4 Website Deployment
- Next.js 15+ App Router application under `website/`.
- Deployed automatically to production on Vercel upon pushing commits to `main`.
- Serves dynamic `/api/download` endpoint that issues HTTP 307 redirects to the latest published GitHub Release installer asset.

---

## 6. Product Roadmap

### 6.1 Version 3.7.0 (Current Target)
- **Zero-Telemetry Hardening (Batch 1 — Complete):** Removal of legacy `TelemetryManager`, startup heartbeat timer, and unused `install_id`. 100% offline guarantee.
- **Optional Student Workspace (Batch 2):** Toggle in Settings (`student_mode_enabled`, default: off) to keep Notch streamlined for general users while dynamically exposing academic tools when desired.
- **Academic Focus Profiles (Batch 3):** Full alignment of `FocusManager` allowlist engine with *Study*, *Revision*, *Online Class*, and *Exam Preparation* profiles.
- **4-Tab Student Workspace UI (Batch 4):** Modular redesign into Session Cockpit, Recurring Timetable Grid, Exam & Assignment Countdown with syllabus topic tracking, and Planned vs. Actual Academic Insights.
- **Full Regression & Staging (Batch 5):** Comprehensive automated testing across dark/light themes and packaging validation.

### 6.2 Future Roadmap Concept: Optional Friend Comparison & Accountability
*(Documentation and specification only; not implemented)*
- **Concept:** Allow students or accountability partners to voluntarily share and compare daily study or focus achievements.
- **Strict Privacy Architecture & Non-Negotiable Constraints:**
  1. **Strictly Opt-In:** Disabled by default. Zero data collected or prepared unless user explicitly enables the feature.
  2. **Aggregates Only:** Transmits only high-level numeric metrics (e.g., total daily focus minutes, Pomodoro intervals completed, or overall study streak).
  3. **Zero Activity Leakage:** Application names (`code.exe`), window titles, browser URLs, document paths, and personal notes NEVER leave the device under any circumstances.
  4. **Peer-to-Peer / Privacy-Preserving:** Uses short-lived share codes or privacy-preserving aggregation without persistent server-side user tracking.

---

## 7. Flagged Areas Requiring Future Investigation

1. **UAC Elevation in Restricted Environments:** In strictly locked-down enterprise or school Windows environments where standard user accounts cannot elevate to Administrator, hosts-file website blocking cannot function; investigation into Windows Filtering Platform (WFP) or local loopback proxy alternatives is flagged for future architectural consideration.
2. **Browser Accessibility Settings:** Certain lightweight browsers or chromium variants running with accessibility disabled require manual activation of accessibility flags to expose the URL bar to Windows UIAutomation.
3. **High-DPI Multi-Monitor Dynamic Scaling:** On heterogeneous multi-monitor setups (e.g., 4K 150% scaling alongside 1080p 100% scaling), Qt cross-screen window reparenting requires ongoing visual regression testing.
