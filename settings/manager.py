from __future__ import annotations

from database.repository import Repository


class SettingsManager:
    _BOOL_KEYS = {
        "autostart", "dark_mode", "minimize_to_tray", "notifications_enabled",
        "debug_tracking", "auto_update_enabled", "notify_updates", "name_prompt_completed",
        "sleepguard_sound_enabled", "sleepguard_sound_reminders",
    }
    _INT_KEYS = {"idle_threshold_s", "daily_limit_minutes"}

    def __init__(self) -> None:
        self._repo = Repository()

    def get(self, key: str, default: str = "") -> str:
        return self._repo.get_setting(key) or default

    def get_bool(self, key: str, default: bool = False) -> bool:
        val = self._repo.get_setting(key)
        if val is None:
            return default
        return val.lower() in ("true", "1", "yes")

    def get_int(self, key: str, default: int = 0) -> int:
        val = self._repo.get_setting(key)
        try:
            return int(val) if val is not None else default
        except ValueError:
            return default

    def set(self, key: str, value: str) -> None:
        self._repo.set_setting(key, value)

    def set_bool(self, key: str, value: bool) -> None:
        self._repo.set_setting(key, "true" if value else "false")

    def set_int(self, key: str, value: int) -> None:
        self._repo.set_setting(key, str(value))

    def all(self) -> dict[str, str]:
        return self._repo.get_all_settings()

    # Personalization Extensions
    @property
    def display_name(self) -> str:
        return self.get("display_name", "")

    @display_name.setter
    def display_name(self, value: str) -> None:
        self.set("display_name", value.strip() if value else "")

    @property
    def name_prompt_completed(self) -> bool:
        return self.get_bool("name_prompt_completed", False)

    @name_prompt_completed.setter
    def name_prompt_completed(self, value: bool) -> None:
        self.set_bool("name_prompt_completed", value)

    # Theme & Appearance Extensions
    @property
    def theme(self) -> str:
        val = self.get("theme", "").lower()
        if val in ("light", "dark", "system"):
            return val
        return "dark" if self.get_bool("dark_mode", True) else "light"

    @theme.setter
    def theme(self, value: str) -> None:
        val = value.lower()
        if val not in ("light", "dark", "system"):
            val = "dark"
        self.set("theme", val)
        if val in ("light", "dark"):
            self.set_bool("dark_mode", val == "dark")

    # SleepGuard Extensions
    @property
    def sleepguard_enabled(self) -> bool:
        return self.get_bool("sleepguard_enabled", True)

    @sleepguard_enabled.setter
    def sleepguard_enabled(self, value: bool) -> None:
        self.set_bool("sleepguard_enabled", value)

    @property
    def sleepguard_action(self) -> str:
        """The power action to execute when SleepGuard timer expires.
        Valid values: lock, sleep, hibernate, shutdown.
        Default: 'lock' (safest option).
        """
        val = self.get("sleepguard_action", "lock").lower()
        if val not in ("lock", "sleep", "hibernate", "shutdown"):
            val = "lock"
        return val

    @sleepguard_action.setter
    def sleepguard_action(self, value: str) -> None:
        val = value.lower()
        if val not in ("lock", "sleep", "hibernate", "shutdown"):
            val = "lock"
        self.set("sleepguard_action", val)

    @property
    def idle_timeout_minutes(self) -> int:
        return self.get_int("idle_timeout_minutes", 20)

    @idle_timeout_minutes.setter
    def idle_timeout_minutes(self, value: int) -> None:
        self.set_int("idle_timeout_minutes", value)

    @property
    def countdown_seconds(self) -> int:
        return self.get_int("countdown_seconds", 60)

    @countdown_seconds.setter
    def countdown_seconds(self, value: int) -> None:
        self.set_int("countdown_seconds", value)

    @property
    def testing_idle_timeout_s(self) -> int:
        return self.get_int("testing_idle_timeout_s", 0)

    @testing_idle_timeout_s.setter
    def testing_idle_timeout_s(self, value: int) -> None:
        self.set_int("testing_idle_timeout_s", value)

    @property
    def shutdown_mode(self) -> str:
        val = self.get("shutdown_mode", "smart").lower()
        if val not in ("smart", "media", "strict"):
            # Map old values if upgrading
            if val == "idle_only": val = "strict"
            elif val == "media_only": val = "smart"
            else: val = "smart"
        return val

    @shutdown_mode.setter
    def shutdown_mode(self, value: str) -> None:
        val = value.lower()
        if val not in ("smart", "media", "strict"):
            val = "smart"
        self.set("shutdown_mode", val)

    @property
    def media_idle_timeout_minutes(self) -> int:
        return self.get_int("media_idle_timeout_minutes", 15)

    @media_idle_timeout_minutes.setter
    def media_idle_timeout_minutes(self, value: int) -> None:
        self.set_int("media_idle_timeout_minutes", value)

    @property
    def media_grace_minutes(self) -> int:
        """Additional grace period (minutes) given when media is actively playing
        at the moment the inactivity threshold is first reached.
        This is a one-shot delay — it cannot be repeated within the same idle cycle.
        Default: 5 minutes. Range: 1–30.
        """
        val = self.get_int("media_grace_minutes", 5)
        return max(1, min(30, val))

    @media_grace_minutes.setter
    def media_grace_minutes(self, value: int) -> None:
        self.set_int("media_grace_minutes", max(1, min(30, int(value))))

    @property
    def bedtime_start(self) -> str:
        return self.get("bedtime_start", "23:00")

    @bedtime_start.setter
    def bedtime_start(self, value: str) -> None:
        self.set("bedtime_start", value)

    @property
    def bedtime_end(self) -> str:
        return self.get("bedtime_end", "06:00")

    @bedtime_end.setter
    def bedtime_end(self, value: str) -> None:
        self.set("bedtime_end", value)

    # SleepGuard Audio Alert Settings
    @property
    def sleepguard_sound_enabled(self) -> bool:
        """Whether SleepGuard plays an audible alert during warning countdown."""
        return self.get_bool("sleepguard_sound_enabled", True)

    @sleepguard_sound_enabled.setter
    def sleepguard_sound_enabled(self, value: bool) -> None:
        self.set_bool("sleepguard_sound_enabled", value)

    @property
    def sleepguard_sound_reminders(self) -> bool:
        """Whether SleepGuard plays additional reminder sounds at countdown thresholds (30s, 10s)."""
        return self.get_bool("sleepguard_sound_reminders", True)

    @sleepguard_sound_reminders.setter
    def sleepguard_sound_reminders(self, value: bool) -> None:
        self.set_bool("sleepguard_sound_reminders", value)

    @property
    def sleepguard_sound_chime(self) -> str:
        """System sound alias played during warning countdown (e.g. SystemExclamation)."""
        return self.get("sleepguard_sound_chime", "SystemExclamation")

    @sleepguard_sound_chime.setter
    def sleepguard_sound_chime(self, value: str) -> None:
        val = value.strip() if value else "SystemExclamation"
        self.set("sleepguard_sound_chime", val)

    @property
    def debug_tracking(self) -> bool:
        return self.get_bool("debug_tracking", False)

    @debug_tracking.setter
    def debug_tracking(self, value: bool) -> None:
        self.set_bool("debug_tracking", value)

    # Updater Extensions
    @property
    def auto_update_enabled(self) -> bool:
        return self.get_bool("auto_update_enabled", True)

    @auto_update_enabled.setter
    def auto_update_enabled(self, value: bool) -> None:
        self.set_bool("auto_update_enabled", value)

    @property
    def notify_updates(self) -> bool:
        return self.get_bool("notify_updates", True)

    @notify_updates.setter
    def notify_updates(self, value: bool) -> None:
        self.set_bool("notify_updates", value)

    @property
    def last_update_check(self) -> str:
        return self.get("last_update_check", "")

    @last_update_check.setter
    def last_update_check(self, value: str) -> None:
        self.set("last_update_check", value)

    # Student Onboarding & Academic Profile Extensions
    @property
    def student_onboarding_completed(self) -> bool:
        return self.get_bool("student_onboarding_completed", False)

    @student_onboarding_completed.setter
    def student_onboarding_completed(self, value: bool) -> None:
        self.set_bool("student_onboarding_completed", value)

    @property
    def student_mode_enabled(self) -> bool:
        """Whether the Student Space and Subjects pages are shown.

        Off by default so Notch stays streamlined for general users. Users who
        finished the student setup wizard before this setting existed keep the
        student tools (the wizard stores an academic level; "Skip" does not).
        """
        stored = self._repo.get_setting("student_mode_enabled")
        if stored is not None:
            return stored.lower() in ("true", "1", "yes")
        return self.student_onboarding_completed and bool(self._repo.get_setting("academic_level"))

    @student_mode_enabled.setter
    def student_mode_enabled(self, value: bool) -> None:
        self.set_bool("student_mode_enabled", value)

    @property
    def academic_level(self) -> str:
        return self.get("academic_level", "intermediate")

    @academic_level.setter
    def academic_level(self, value: str) -> None:
        self.set("academic_level", value)

    @property
    def academic_stream(self) -> str:
        return self.get("academic_stream", "mpc")

    @academic_stream.setter
    def academic_stream(self, value: str) -> None:
        self.set("academic_stream", value)

    @property
    def academic_year(self) -> str:
        return self.get("academic_year", "Class 11")

    @academic_year.setter
    def academic_year(self, value: str) -> None:
        self.set("academic_year", value)

    @property
    def daily_study_goal_minutes(self) -> int:
        return self.get_int("daily_study_goal_minutes", 180)

    @daily_study_goal_minutes.setter
    def daily_study_goal_minutes(self, value: int) -> None:
        self.set_int("daily_study_goal_minutes", value)

    @property
    def preferred_focus_preset(self) -> str:
        return self.get("preferred_focus_preset", "pomodoro_25")

    @preferred_focus_preset.setter
    def preferred_focus_preset(self, value: str) -> None:
        self.set("preferred_focus_preset", value)

