import threading
import time

import telebot


class TelegramBridge:
    def __init__(self, bot_token, brain_function, execute_function, authorized_chat_id, authorized_user_id):
        if authorized_chat_id is None or not str(authorized_chat_id).strip():
            raise ValueError("A preconfigured TELEGRAM_ALLOWED_CHAT_ID is required.")
        try:
            self.authorized_chat_id = int(str(authorized_chat_id).strip())
        except ValueError as exc:
            raise ValueError("TELEGRAM_ALLOWED_CHAT_ID must be a numeric Telegram chat ID.") from exc

        if authorized_user_id is None or not str(authorized_user_id).strip():
            raise ValueError("A preconfigured TELEGRAM_ALLOWED_USER_ID is required.")
        try:
            self.authorized_user_id = int(str(authorized_user_id).strip())
        except ValueError as exc:
            raise ValueError("TELEGRAM_ALLOWED_USER_ID must be a numeric Telegram user ID.") from exc

        if self.authorized_chat_id <= 0 or self.authorized_user_id <= 0:
            raise ValueError("Telegram chat and user IDs must be positive integers.")

        self.bot = telebot.TeleBot(bot_token)
        self.brain_function = brain_function
        self.execute_function = execute_function
        self._thread = None
        self._stop_event = threading.Event()
        self._stop_timeout = 30.0
        self._shutdown_thread = None
        self._shutdown_error = None
        self._shutdown_started = False
        self._stopped = False

        print("[*] Mobile Bridge initialized with a configured chat allowlist.")

        @self.bot.message_handler(func=lambda message: True)
        def handle_remote_command(message):
            chat = getattr(message, "chat", None)
            if chat is None or getattr(chat, "type", None) != "private":
                print("[!] Telegram command rejected: only private chats are allowed.")
                return

            chat_id = getattr(chat, "id", None)
            if chat_id != self.authorized_chat_id:
                print("[!] Telegram command rejected: unauthorized private chat.")
                return

            sender = getattr(message, "from_user", None)
            sender_id = getattr(sender, "id", None)
            if (
                sender is None
                or isinstance(sender_id, bool)
                or not isinstance(sender_id, int)
                or sender_id != self.authorized_user_id
                or getattr(sender, "is_bot", False)
            ):
                print("[!] Telegram command rejected: unauthorized sender.")
                return

            user_text = message.text or ""
            stripped_text = user_text.strip()

            if not stripped_text:
                self._send_message(chat_id, "Please send a text command.")
                return

            command = stripped_text.split(maxsplit=1)[0].split("@", 1)[0].lower()
            if command == "/start":
                self._send_message(
                    chat_id,
                    "ENIGM0 is online. Your Telegram account is authorized. "
                    "Send me a message to talk to your configured AI provider.",
                )
                return

            if command == "/help":
                self._send_message(
                    chat_id,
                    "Send a text message to talk to ENIGM0. "
                    "Only the configured private Telegram account is authorized.",
                )
                return

            print(f"\n[Phone]: {user_text}")

            try:
                # Typing indicators are best-effort and must not prevent a reply.
                try:
                    self.bot.send_chat_action(chat_id, "typing")
                except Exception as exc:
                    print(
                        "[!] Telegram typing indicator unavailable: "
                        f"{type(exc).__name__}"
                    )

                ai_decision = self.brain_function(user_text)
                result_message = self.execute_function(ai_decision)
                if self._send_message(chat_id, str(result_message)):
                    print("[*] ENIGM0 response sent to the authorized Telegram chat.")
            except Exception as exc:
                print(
                    "[!] Telegram request processing failed: "
                    f"{type(exc).__name__}"
                )
                self._send_message(
                    chat_id,
                    "System error while processing the request.",
                )

    def _send_message(self, chat_id, text):
        """Send a standalone chat message without referencing an older message.

        Telegram may reject reply_to references for updates that are replayed
        after downtime or are otherwise no longer addressable. A normal
        sendMessage call avoids coupling delivery to the source message ID.
        """
        try:
            self.bot.send_message(chat_id, str(text))
            return True
        except Exception as exc:
            print(
                "[!] Telegram message delivery failed: "
                f"{type(exc).__name__}"
            )
            return False

    def start_listening(self):
        if not self._stop_event.is_set():
            self.bot.polling(non_stop=True)

    def run_in_background(self):
        if self._stopped or self._shutdown_started or self._stop_event.is_set():
            raise RuntimeError(
                "A stopped Telegram Bridge cannot be restarted; create a new bridge."
            )

        if self._thread is not None:
            if self._thread.is_alive():
                return
            raise RuntimeError(
                "Telegram polling worker has exited; create a new bridge."
            )

        self._thread = threading.Thread(
            target=self.start_listening,
            name="ENIGM0-TelegramBridge",
            daemon=True,
        )
        self._thread.start()
        print("[*] Mobile Bridge is listening for the configured Telegram chat.")

    def _close_telegram_workers(self):
        """Close pyTelegramBotAPI's handler pool from a bounded helper thread."""
        try:
            self.bot.stop_bot()
        except Exception as exc:
            self._shutdown_error = exc

    def stop(self):
        """Stop polling, then wait for the Telegram handler workers to exit."""
        if self._stopped:
            return True

        deadline = time.monotonic() + self._stop_timeout
        self._stop_event.set()

        try:
            self.bot.stop_polling()
        except Exception as exc:
            print(f"[!] Telegram polling shutdown warning: {exc}")

        # Do not close the handler pool while polling can still enqueue work.
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=max(0.0, deadline - time.monotonic()))

        if thread is not None and thread.is_alive():
            raise TimeoutError(
                "Telegram polling worker did not stop before the shutdown deadline."
            )

        # stop_bot() closes and joins pyTelegramBotAPI's separate message-handler
        # workers. It has no timeout, so isolate it and enforce our own deadline.
        if not self._shutdown_started:
            stop_bot = getattr(self.bot, "stop_bot", None)
            if not callable(stop_bot):
                raise RuntimeError(
                    "Telegram client has no stop_bot() method; handler shutdown "
                    "cannot be verified."
                )

            self._shutdown_started = True
            self._shutdown_thread = threading.Thread(
                target=self._close_telegram_workers,
                name="ENIGM0-TelegramShutdown",
                daemon=True,
            )
            try:
                self._shutdown_thread.start()
            except Exception:
                self._shutdown_started = False
                self._shutdown_thread = None
                raise

        shutdown_thread = self._shutdown_thread
        if shutdown_thread is not None and shutdown_thread.is_alive():
            shutdown_thread.join(timeout=max(0.0, deadline - time.monotonic()))

        if shutdown_thread is not None and shutdown_thread.is_alive():
            raise TimeoutError(
                "Telegram message-handler workers did not stop before the "
                "shutdown deadline."
            )

        if self._shutdown_error is not None:
            raise RuntimeError(
                "Telegram message-handler worker shutdown failed."
            ) from self._shutdown_error

        self._thread = None
        self._stopped = True
        print("[*] Telegram Bridge stopped.")
        return True