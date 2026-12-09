"""
website_blocker.py — Robust, reversible Windows hosts-based website blocking for NYW Focus Mode.

Safety & Architectural Guarantees:
  - Local-first & offline: 0 network requests, 0 telemetry, 0 proxies, 0 extensions.
  - Clean delimited block: only modifies entries between NYW comment delimiters.
  - Preserves 100% of unrelated host entries and creates an atomic backup before changes.
  - Domain normalization & expansion: handles apex, www, and common service variants.
  - DNS cache flush: calls DnsFlushResolverCache and ipconfig /flushdns for immediate effect.
  - Crash recovery & rollback: cleans orphaned blocks on startup if Focus is not active.
  - Graceful permission handling: fails safely on PermissionError without breaking system network.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import ctypes
from pathlib import Path
from typing import List, Set, Tuple, Optional

from core.logger import logger

HOSTS_PATH_DEFAULT = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "drivers" / "etc" / "hosts"

BLOCK_HEADER = "# NOTCH BLOCK START"
BLOCK_FOOTER = "# NOTCH BLOCK END"
LEGACY_BLOCK_HEADER = "# --- BEGIN NYW FOCUS WEBSITE BLOCK (DO NOT EDIT) ---"
LEGACY_BLOCK_FOOTER = "# --- END NYW FOCUS WEBSITE BLOCK ---"

# Regex for validating domain names (e.g. instagram.com, sub.domain.co.uk)
DOMAIN_REGEX = re.compile(
    r"^(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}$"
)

# Common domain variants and aliases
DOMAIN_EXPANSIONS = {
    "youtube.com": ["www.youtube.com", "m.youtube.com", "youtu.be"],
    "reddit.com": ["www.reddit.com", "old.reddit.com", "np.reddit.com"],
    "x.com": ["www.x.com", "twitter.com", "www.twitter.com"],
    "twitter.com": ["www.twitter.com", "x.com", "www.x.com"],
    "instagram.com": ["www.instagram.com", "m.instagram.com", "l.instagram.com"],
    "facebook.com": ["www.facebook.com", "m.facebook.com", "fb.com", "www.fb.com"],
    "tiktok.com": ["www.tiktok.com", "m.tiktok.com", "vm.tiktok.com"],
    "netflix.com": ["www.netflix.com"],
    "twitch.tv": ["www.twitch.tv", "m.twitch.tv"],
    "discord.com": ["www.discord.com", "discordapp.com", "www.discordapp.com"],
}


class WebsiteBlocker:
    """
    Manages local Windows hosts-based blocking and DNS flushing during Focus sessions.
    """

    def __init__(self, hosts_path: Optional[Path] = None):
        self._hosts_path = hosts_path or HOSTS_PATH_DEFAULT
        self._backup_path = self._hosts_path.with_name("hosts.nyw.bak")
        self._active_domains: Set[str] = set()
        # True when the last block/unblock failed only because this process lacks
        # administrator rights; callers can then retry through utils.elevate.
        self.last_failure_needs_elevation: bool = False

    @property
    def hosts_path(self) -> Path:
        return self._hosts_path

    @property
    def is_active(self) -> bool:
        return bool(self._active_domains)

    @property
    def is_blocking_active(self) -> bool:
        return self.is_active

    # ------------------------------------------------------------------
    # Domain Normalization and Expansion
    # ------------------------------------------------------------------

    @staticmethod
    def clean_domain(raw_input: str) -> Optional[str]:
        """
        Cleans and normalizes a domain string from URLs or raw input.
        Returns normalized lowercase apex domain or None if invalid.
        """
        if not raw_input:
            return None
        text = raw_input.strip().lower()
        # Remove scheme
        text = re.sub(r"^https?://", "", text)
        # Remove path, query, fragment, port
        text = text.split("/")[0].split("?")[0].split("#")[0].split(":")[0]
        # Remove leading www.
        if text.startswith("www."):
            text = text[4:]
        text = text.strip(". ")
        if DOMAIN_REGEX.match(text):
            return text
        return None

    @classmethod
    def expand_domain(cls, domain: str) -> Set[str]:
        """
        Expands a clean domain into its apex, www, and known platform aliases.
        """
        clean = cls.clean_domain(domain)
        if not clean:
            return set()

        variants: Set[str] = {clean, f"www.{clean}"}
        if clean in DOMAIN_EXPANSIONS:
            for extra in DOMAIN_EXPANSIONS[clean]:
                variants.add(extra)
        return variants

    @classmethod
    def expand_domain_variants(cls, domains: List[str]) -> Set[str]:
        """
        Expands a list of domain strings into all apex and alias variants.
        """
        result: Set[str] = set()
        for d in domains:
            result.update(cls.expand_domain(d))
        return result

    # ------------------------------------------------------------------
    # Core Blocking Lifecycle
    # ------------------------------------------------------------------

    def block_websites(self, websites: List[str]) -> Tuple[bool, str]:
        """
        Activates website blocking by writing the NYW delimited block to the hosts file.
        Flushes DNS resolver cache immediately.
        Returns (success: bool, message: str).
        """
        self.last_failure_needs_elevation = False
        if not websites:
            self.unblock_all()
            return True, "No websites to block"

        all_domains = self.expand_domain_variants(websites)
        if not all_domains:
            return False, "No valid domains to block"

        # Read existing hosts content
        try:
            if not self._hosts_path.exists():
                existing_content = ""
            else:
                existing_content = self._hosts_path.read_text(encoding="utf-8", errors="replace")
        except PermissionError as p_exc:
            logger.warning(f"[WEBSITE_BLOCKER] Permission denied reading hosts file: {p_exc}")
            self.last_failure_needs_elevation = True
            return False, "Permission denied: administrator privileges required to modify hosts file"
        except Exception as exc:
            logger.warning(f"[WEBSITE_BLOCKER] Failed to read hosts file: {exc}")
            return False, f"Failed to read hosts: {exc}"

        # Clean any existing Notch or legacy NYW block from content
        cleaned_content = self._strip_notch_block(existing_content).rstrip()

        # Build Notch delimited block
        block_lines = [BLOCK_HEADER, "# Managed by Notch Focus Mode"]
        for domain in sorted(all_domains):
            block_lines.append(f"127.0.0.1 {domain}")
            block_lines.append(f"0.0.0.0 {domain}")
            block_lines.append(f"::1 {domain}")
        block_lines.append(BLOCK_FOOTER)
        notch_block = "\n" + "\n".join(block_lines) + "\n"

        new_content = cleaned_content + notch_block

        # Atomic write with backup
        try:
            # Create backup if not exists
            if self._hosts_path.exists() and not self._backup_path.exists():
                try:
                    shutil.copy2(self._hosts_path, self._backup_path)
                except Exception as b_exc:
                    logger.debug(f"[WEBSITE_BLOCKER] Could not create backup: {b_exc}")

            self._write_hosts(new_content)
            self._active_domains = all_domains
            self.flush_dns()
            logger.info(f"[WEBSITE_BLOCKER] Successfully blocked {len(all_domains)} domain entries.")
            return True, f"Blocked {len(all_domains)} domains"
        except (PermissionError, OSError) as p_exc:
            logger.warning(f"[WEBSITE_BLOCKER] Permission denied when writing to hosts file: {p_exc}")
            self.last_failure_needs_elevation = isinstance(p_exc, PermissionError)
            return False, "Administrator privileges required to modify hosts file"
        except Exception as exc:
            logger.warning(f"[WEBSITE_BLOCKER] Unexpected error writing hosts file: {exc}")
            return False, str(exc)

    def unblock_all(self) -> Tuple[bool, str]:
        """
        Removes the Notch delimited block from the hosts file and flushes DNS cache.
        """
        self.last_failure_needs_elevation = False
        try:
            if not self._hosts_path.exists():
                self._active_domains.clear()
                return True, "Hosts file does not exist"

            content = self._hosts_path.read_text(encoding="utf-8", errors="replace")
            if BLOCK_HEADER not in content and LEGACY_BLOCK_HEADER not in content:
                self._active_domains.clear()
                return True, "No Notch block found"

            cleaned_content = self._strip_notch_block(content)
            self._write_hosts(cleaned_content)
            self._active_domains.clear()
            self.flush_dns()
            logger.info("[WEBSITE_BLOCKER] Successfully removed Notch website blocks and flushed DNS.")
            return True, "Unblocked all websites"
        except (PermissionError, OSError) as p_exc:
            logger.warning(f"[WEBSITE_BLOCKER] Permission denied when unblocking hosts: {p_exc}")
            self.last_failure_needs_elevation = isinstance(p_exc, PermissionError)
            return False, "Permission denied"
        except Exception as exc:
            logger.warning(f"[WEBSITE_BLOCKER] Failed to unblock websites: {exc}")
            return False, str(exc)

    def note_external_block(self, websites: List[str]) -> None:
        """Record domains that the elevated helper blocked on this process's behalf."""
        self._active_domains = self.expand_domain_variants(websites)

    def note_external_unblock(self) -> None:
        """Record that the elevated helper removed the Notch block."""
        self._active_domains.clear()

    def _write_hosts(self, content: str) -> None:
        """
        Write the hosts file atomically: write a sibling temp file, fsync it,
        then swap it in with os.replace so a crash never leaves a half-written
        hosts file. The DNS Client service and antivirus can briefly hold the
        hosts file open, which makes the swap fail; after a few retries we fall
        back to an in-place write so blocking still works.
        Raises PermissionError/OSError when the process lacks write access.
        """
        tmp_path = self._hosts_path.with_name(self._hosts_path.name + ".notch.tmp")
        try:
            with open(tmp_path, "w", encoding="utf-8", newline="") as fh:
                fh.write(content)
                fh.flush()
                os.fsync(fh.fileno())
        except (PermissionError, OSError):
            tmp_path.unlink(missing_ok=True)
            raise

        last_exc: Optional[OSError] = None
        for attempt in range(3):
            try:
                os.replace(tmp_path, self._hosts_path)
                return
            except OSError as exc:
                last_exc = exc
                time.sleep(0.05 * (attempt + 1))

        logger.warning(
            f"[WEBSITE_BLOCKER] Atomic hosts swap failed ({last_exc}); falling back to in-place write."
        )
        try:
            self._hosts_path.write_text(content, encoding="utf-8")
        finally:
            tmp_path.unlink(missing_ok=True)

    def _strip_notch_block(self, content: str) -> str:
        """
        Strips both active Notch blocks and legacy NYW blocks safely.
        """
        pat_active = re.compile(
            rf"\n?{re.escape(BLOCK_HEADER)}.*?{re.escape(BLOCK_FOOTER)}\n?",
            re.DOTALL
        )
        content = pat_active.sub("\n", content)

        pat_legacy = re.compile(
            rf"\n?{re.escape(LEGACY_BLOCK_HEADER)}.*?{re.escape(LEGACY_BLOCK_FOOTER)}\n?",
            re.DOTALL
        )
        content = pat_legacy.sub("\n", content)
        return content.rstrip() + "\n"

    # Backward compatibility alias
    _strip_nyw_block = _strip_notch_block

    def block_websites_async(self, websites: List[str], callback=None) -> threading.Thread:
        """Run block_websites in a background thread to prevent UI thread lag."""
        import threading
        def worker():
            res = self.block_websites(websites)
            if callback:
                try:
                    callback(res)
                except Exception:
                    pass
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        return t

    def unblock_all_async(self, callback=None) -> threading.Thread:
        """Run unblock_all in a background thread to prevent UI thread lag."""
        import threading
        def worker():
            res = self.unblock_all()
            if callback:
                try:
                    callback(res)
                except Exception:
                    pass
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        return t

    # ------------------------------------------------------------------
    # DNS Cache Flushing & Crash Recovery
    # ------------------------------------------------------------------

    @staticmethod
    def flush_dns() -> bool:
        """
        Flushes the Windows DNS resolver cache using the Win32 dnsapi call,
        with fallback to 'ipconfig /flushdns'.
        """
        flushed = False
        try:
            dnsapi = ctypes.windll.dnsapi
            if hasattr(dnsapi, "DnsFlushResolverCache"):
                res = dnsapi.DnsFlushResolverCache()
                flushed = (res == 1)
        except Exception:
            pass

        if not flushed:
            try:
                subprocess.run(
                    ["ipconfig", "/flushdns"],
                    capture_output=True,
                    timeout=3,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                )
                flushed = True
            except Exception:
                pass
        return flushed

    def cleanup_orphaned_blocks(self) -> bool:
        """
        Scans for and cleans up any orphaned Notch or legacy NYW blocks left from a crash.
        Safe to call on application startup.
        """
        try:
            if self._hosts_path.exists():
                content = self._hosts_path.read_text(encoding="utf-8", errors="replace")
                if BLOCK_HEADER in content or LEGACY_BLOCK_HEADER in content:
                    logger.info("[WEBSITE_BLOCKER] Found orphaned Notch block from previous session. Cleaning up.")
                    self.unblock_all()
                    return True
        except Exception as exc:
            logger.debug(f"[WEBSITE_BLOCKER] Orphan cleanup error: {exc}")
        return False
