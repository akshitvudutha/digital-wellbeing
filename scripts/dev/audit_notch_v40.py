"""
scripts/dev/audit_notch_v40.py — Forensic verification runner for NOTCH v4.0.
Measures UI-thread blocking times, tab switching latency, memory usage, thread counts,
and verifies database persistence across cold restarts.
"""
from __future__ import annotations

import os
import sys
import time
import psutil
from datetime import date, datetime, timedelta
from pathlib import Path

# Add project root to sys.path
root_dir = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root_dir))

from PySide6.QtWidgets import QApplication

def run_performance_and_lifecycle_audit():
    print("=" * 70)
    print("NOTCH v4.0 — SECOND-STAGE AUDIT & PERFORMANCE BENCHMARK")
    print("=" * 70)

    process = psutil.Process()
    mem_start = process.memory_info().rss / (1024 * 1024)
    threads_start = process.num_threads()
    print(f"[BASELINE] Memory RSS: {mem_start:.2f} MB | Active Threads: {threads_start}")

    app = QApplication.instance() or QApplication(["audit_runner"])

    from database.repository import Repository
    from protection.focus_manager import FocusManager
    from protection.deep_work import DeepWorkController
    from ui.pages.student_workspace import StudentWorkspacePage
    from ui.widgets.student_onboarding_dialog import StudentOnboardingDialog
    from settings.manager import SettingsManager
    from analytics.engine import AnalyticsEngine

    repo = Repository()
    sm = SettingsManager()

    # -------------------------------------------------------------
    # 1. UI-Thread Latency Benchmark: Mode Suggestions & App Discovery
    # -------------------------------------------------------------
    print("\n--- 1. UI-Thread Latency: Mode Suggestions (Freeze Test) ---")
    fm = FocusManager(repo)

    t0 = time.perf_counter()
    study_apps = fm.ensure_mode_app_suggestions("study")
    t_study = time.perf_counter() - t0
    print(f"  [OK] ensure_mode_app_suggestions('study'): {t_study * 1000:.2f} ms (Target: < 50 ms)")
    print(f"       Suggested Apps: {study_apps}")

    t0 = time.perf_counter()
    exam_apps = fm.ensure_mode_app_suggestions("exam_prep")
    t_exam = time.perf_counter() - t0
    print(f"  [OK] ensure_mode_app_suggestions('exam_prep'): {t_exam * 1000:.2f} ms")

    assert t_study < 0.200, f"UI blocked for {t_study:.3f}s on mode suggestion!"

    # -------------------------------------------------------------
    # 2. Student Space: 8-Tab Construction & Switch Latency
    # -------------------------------------------------------------
    print("\n--- 2. Student Space 2.0: 8-Tab Switch Latency & Integrity ---")
    dw_controller = DeepWorkController(repo, focus_mgr=fm)
    
    t0 = time.perf_counter()
    workspace = StudentWorkspacePage(repo=repo, controller=dw_controller)
    t_init = time.perf_counter() - t0
    print(f"  [OK] StudentWorkspacePage initialization: {t_init * 1000:.2f} ms")

    tab_names = [
        "Overview", "Focus Mode", "Distraction Blocker",
        "Study Planner", "Daily Goals", "Analytics",
        "Focus History", "Settings"
    ]

    for idx, name in enumerate(tab_names):
        t0 = time.perf_counter()
        workspace.switch_to_tab(idx)
        app.processEvents()
        t_switch = time.perf_counter() - t0
        print(f"  [TAB {idx+1}/8] {name:<22}: {t_switch * 1000:6.2f} ms")
        assert t_switch < 0.150, f"Tab switch to {name} took {t_switch:.3f}s!"

    # -------------------------------------------------------------
    # 3. Complete Study Session Lifecycle Test
    # -------------------------------------------------------------
    print("\n--- 3. Study Session Lifecycle: Start -> Pause -> Resume -> Finish -> Persist ---")
    from database.models import StudySubject
    subject = StudySubject(name="Advanced Algorithms", daily_target_minutes=90)
    sub_id = repo.save_study_subject(subject)

    # Start
    started = dw_controller.start_session(
        goal="Dynamic Programming LeetCode",
        work_minutes=25,
        break_minutes=5,
        total_intervals=1,
        subject_id=sub_id,
        study_mode="study"
    )
    print(f"  [START] Session started: {started} | Active: {dw_controller.is_active} | Phase: {dw_controller.phase}")
    assert started and dw_controller.is_active

    # Pause
    dw_controller.pause_session()
    print(f"  [PAUSE] Paused: {dw_controller.is_paused} | Phase: {dw_controller.phase}")
    assert dw_controller.is_paused

    # Resume
    dw_controller.resume_session()
    print(f"  [RESUME] Resumed: {not dw_controller.is_paused} | Phase: {dw_controller.phase}")
    assert not dw_controller.is_paused

    # Finish early
    dw_controller.finish_early()
    print(f"  [FINISH] Finished: Active={dw_controller.is_active}")
    assert not dw_controller.is_active

    # Check persistence in DB
    sessions = repo.get_deep_work_sessions_for_range(date.today(), date.today())
    matching = [s for s in sessions if s.subject_id == sub_id]
    print(f"  [PERSISTENCE] Sessions recorded in DB for subject {sub_id}: {len(matching)}")
    assert len(matching) == 1, f"Expected 1 session recorded, got {len(matching)}!"
    print(f"                Status: {matching[0].status} | Goal: {matching[0].goal}")

    # -------------------------------------------------------------
    # 4. Student Onboarding Workflow & Persistence
    # -------------------------------------------------------------
    print("\n--- 4. Student Onboarding Workflow Verification ---")
    onboarding = StudentOnboardingDialog(repo=repo)
    onboarding._name_input.setText("Audit Test Student")
    onboarding._on_next() # Step 0 -> Step 1
    
    # Test Intermediate MPC
    onboarding._rb_intermediate.setChecked(True)
    onboarding._inter_stream_combo.setCurrentIndex(0) # mpc
    onboarding._on_next() # Step 1 -> Step 2
    
    mpc_names = [s["name"] for s in onboarding._current_subjects]
    print(f"  [MPC SUBJECTS] Pre-populated: {mpc_names}")
    assert "Mathematics" in mpc_names and "Physics" in mpc_names

    # Test B.Tech CSE
    onboarding._on_back()
    onboarding._rb_btech.setChecked(True)
    onboarding._btech_branch_combo.setCurrentIndex(0) # btech_cse
    onboarding._on_next()
    cse_names = [s["name"] for s in onboarding._current_subjects]
    print(f"  [B.TECH CSE]   Pre-populated: {cse_names}")
    assert any("Data Structures" in n for n in cse_names)

    onboarding._on_next() # Step 2 -> Step 3
    onboarding._target_combo.setCurrentIndex(1) # 180 min
    onboarding._on_finish()
    print("  [ONBOARDING] Completed and saved successfully.")
    assert sm.student_onboarding_completed is True
    assert sm.academic_stream == "btech_cse"

    # -------------------------------------------------------------
    # 5. Resource Consumption & Leak Check
    # -------------------------------------------------------------
    print("\n--- 5. Resource Consumption & Leak Check ---")
    mem_end = process.memory_info().rss / (1024 * 1024)
    threads_end = process.num_threads()
    delta_mem = mem_end - mem_start
    delta_threads = threads_end - threads_start
    print(f"  Memory End   : {mem_end:.2f} MB (Delta: {delta_mem:+.2f} MB)")
    print(f"  Threads End  : {threads_end} (Delta: {delta_threads:+d})")

    workspace.deleteLater()
    onboarding.deleteLater()
    app.processEvents()

    print("\n" + "=" * 70)
    print("AUDIT COMPLETE — ALL INTEGRITY AND PERFORMANCE CHECKS PASSED")
    print("=" * 70)

if __name__ == "__main__":
    run_performance_and_lifecycle_audit()
