
"""Lifecycle management for optional ENIGM0 background services."""


def stop_background_services(telegram_bridge=None, omni_logger=None):
    """Stop optional services independently and return their shutdown errors."""
    errors = {}

    if telegram_bridge is not None:
        try:
            telegram_bridge.stop()
            print("[*] Telegram Bridge stopped.")
        except Exception as exc:
            errors["telegram"] = str(exc)
            print(f"[!] Telegram shutdown error: {exc}")

    if omni_logger is not None:
        try:
            omni_logger.stop()
            print("[*] Omni-Logger stopped.")
        except Exception as exc:
            errors["omni_logger"] = str(exc)
            print(f"[!] Omni-Logger shutdown error: {exc}")

    return errors
