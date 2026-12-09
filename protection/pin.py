from __future__ import annotations

import hashlib
import hmac
import math
import os
import threading
import time
from typing import Callable, Optional

from database.repository import Repository
from core.logger import logger

# Wrong-PIN throttling: the first few mistakes are free, then each further
# mistake locks verification for an exponentially growing period. State is kept
# in settings so restarting Notch does not reset it.
FREE_ATTEMPTS = 5
BASE_LOCKOUT_S = 30
MAX_LOCKOUT_S = 15 * 60

_SETTING_FAILED = "pin_failed_attempts"
_SETTING_LOCKED_UNTIL = "pin_locked_until"


class PINManager:
    def __init__(self, repo: Repository, clock: Callable[[], float] = time.time) -> None:
        self._repo = repo
        self._lock = threading.Lock()
        self._clock = clock

    def _hash_pin(self, pin: str, salt: bytes) -> bytes:
        return hashlib.pbkdf2_hmac(
            'sha256',
            pin.encode('utf-8'),
            salt,
            100000
        )

    def is_enabled(self) -> bool:
        """Check if PIN protection is enabled."""
        return bool(self._repo.get_setting("pin_hash"))

    def set_pin(self, pin: str) -> bool:
        """Set or update the PIN. Must be 4-8 digits."""
        if not pin.isdigit() or not (4 <= len(pin) <= 8):
            return False
            
        salt = os.urandom(16)
        hashed = self._hash_pin(pin, salt)
        
        with self._lock:
            self._repo.set_setting("pin_salt", salt.hex())
            self._repo.set_setting("pin_hash", hashed.hex())
            self._reset_failures()
            logger.info("PIN updated successfully")
            return True

    def disable_pin(self) -> None:
        """Remove the PIN."""
        with self._lock:
            self._repo.set_setting("pin_salt", "")
            self._repo.set_setting("pin_hash", "")
            self._reset_failures()
            logger.info("PIN disabled")

    # ------------------------------------------------------------------
    # Wrong-attempt throttling
    # ------------------------------------------------------------------

    def _get_float(self, key: str) -> float:
        try:
            return float(self._repo.get_setting(key) or 0)
        except (TypeError, ValueError):
            return 0.0

    def _reset_failures(self) -> None:
        self._repo.set_setting(_SETTING_FAILED, "0")
        self._repo.set_setting(_SETTING_LOCKED_UNTIL, "0")

    def _record_failure(self) -> None:
        failures = int(self._get_float(_SETTING_FAILED)) + 1
        self._repo.set_setting(_SETTING_FAILED, str(failures))
        if failures >= FREE_ATTEMPTS:
            over = failures - FREE_ATTEMPTS
            lockout = min(MAX_LOCKOUT_S, BASE_LOCKOUT_S * (2 ** over))
            self._repo.set_setting(_SETTING_LOCKED_UNTIL, str(self._clock() + lockout))
            logger.warning("PIN locked for %ss after %s wrong attempts", lockout, failures)

    def lockout_remaining_seconds(self) -> int:
        """Seconds until PIN entry is allowed again (0 when not locked)."""
        remaining = self._get_float(_SETTING_LOCKED_UNTIL) - self._clock()
        return max(0, math.ceil(remaining))

    def failure_message(self) -> str:
        """Text for a PIN dialog after verify_pin() returned False."""
        remaining = self.lockout_remaining_seconds()
        if remaining > 0:
            if remaining >= 60:
                return f"Too many wrong attempts. Try again in {math.ceil(remaining / 60)} min."
            return f"Too many wrong attempts. Try again in {remaining}s."
        return "Incorrect PIN. Try again."

    def verify_pin(self, pin: str) -> bool:
        """Verify the given PIN against the stored hash."""
        if not self.is_enabled():
            return True # If no PIN is set, verification passes

        with self._lock:
            if self.lockout_remaining_seconds() > 0:
                logger.warning("PIN verification refused: locked out after repeated wrong attempts")
                return False

            salt_hex = self._repo.get_setting("pin_salt")
            hash_hex = self._repo.get_setting("pin_hash")

            if not salt_hex or not hash_hex:
                return False

            try:
                salt = bytes.fromhex(salt_hex)
                expected_hash = bytes.fromhex(hash_hex)
            except ValueError:
                logger.error("Failed to decode PIN salt/hash")
                return False

            actual_hash = self._hash_pin(pin, salt)
            if hmac.compare_digest(actual_hash, expected_hash):
                if self._get_float(_SETTING_FAILED) > 0:
                    self._reset_failures()
                return True
            self._record_failure()
            return False
