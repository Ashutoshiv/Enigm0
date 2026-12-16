
import threading
from datetime import datetime

import pygetwindow as gw
import pyperclip


class OmniLogger:
    def __init__(self, enabled=False):
        self.enabled = bool(enabled)
        self.is_logging = False
        self.current_window = ""
        self.last_clipboard = ""
        self.context_log = []

        self._stop_event = threading.Event()
        self._thread = None

    def _monitor_loop(self):
        """Monitor activity only while explicitly enabled."""
        while self.is_logging and not self._stop_event.is_set():
            try:
                active_window = gw.getActiveWindow()
                if active_window is not None:
                    title = active_window.title
                    if title and title != self.current_window:
                        self.current_window = title
                        timestamp = datetime.now().strftime("%I:%M %p")
                        log_entry = (
                            f"[{timestamp}] User switched to application/tab: "
                            f"{self.current_window}"
                        )
                        self.context_log.append(log_entry)
                        print(f"\n[Omni-Logger] {log_entry}")

                clipboard_content = pyperclip.paste()
                if clipboard_content and clipboard_content != self.last_clipboard:
                    self.last_clipboard = clipboard_content
                    snippet = (
                        clipboard_content[:150] + "..."
                        if len(clipboard_content) > 150
                        else clipboard_content
                    )
                    timestamp = datetime.now().strftime("%I:%M %p")
                    log_entry = (
                        f"[{timestamp}] User copied text to clipboard: "
                        f"'{snippet}'"
                    )
                    self.context_log.append(log_entry)
                    print(f"\n[Omni-Logger] {log_entry}")

                if len(self.context_log) > 30:
                    self.context_log.pop(0)

            except Exception:
                pass

            self._stop_event.wait(1.5)

    def start(self):
        """Start monitoring only when explicitly enabled."""
        if not self.enabled:
            print(
                "[*] Omni-Logger disabled. "
                "Set ENIGM0_ENABLE_OMNI_LOGGER=true to opt in."
            )
            return

        if self._thread is not None and self._thread.is_alive():
            return

        self._stop_event.clear()
        self.is_logging = True

        self._thread = threading.Thread(
            target=self._monitor_loop,
            name="ENIGM0-OmniLogger",
            daemon=True,
        )
        self._thread.start()
        print("[*] Omni-Logger enabled by configuration.")

    def stop(self):
        """Stop monitoring and verify that the worker exits."""
        self.is_logging = False
        self._stop_event.set()

        thread = self._thread

        if thread is not None and thread.is_alive():
            thread.join(timeout=3)

        if thread is not None and thread.is_alive():
            raise TimeoutError(
                "Omni-Logger worker did not stop within 3 seconds."
            )

        self._thread = None
        print("[*] Omni-Logger stopped.")
        return True
    def get_recent_context(self):
        """Return recent computer activity."""
        if not self.context_log:
            return "No recent computer activity detected."
        return "\n".join(self.context_log)
