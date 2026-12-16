import threading

import telebot


class TelegramBridge:
    def __init__(self, bot_token, brain_function, execute_function, authorized_chat_id):
        if authorized_chat_id is None or not str(authorized_chat_id).strip():
            raise ValueError("A preconfigured TELEGRAM_ALLOWED_CHAT_ID is required.")
        try:
            self.authorized_chat_id = int(str(authorized_chat_id).strip())
        except ValueError as exc:
            raise ValueError("TELEGRAM_ALLOWED_CHAT_ID must be a numeric Telegram chat ID.") from exc

        self.bot = telebot.TeleBot(bot_token)
        self.brain_function = brain_function
        self.execute_function = execute_function
        self._thread = None
        self._stop_event = threading.Event()

        print("[*] Mobile Bridge initialized with a configured chat allowlist.")

        @self.bot.message_handler(func=lambda message: True)
        def handle_remote_command(message):
            chat_id = message.chat.id
            user_text = message.text or ""

            if chat_id != self.authorized_chat_id:
                print(f"[!] Unauthorized Telegram access attempt from Chat ID {chat_id}")
                return

            if not user_text.strip():
                self.bot.reply_to(message, "Please send a text command.")
                return

            print(f"\n[Phone]: {user_text}")
            self.bot.send_chat_action(chat_id, "typing")

            try:
                ai_decision = self.brain_function(user_text)
                result_message = self.execute_function(ai_decision)
                self.bot.reply_to(message, str(result_message))
                print("[*] ENIGM0 response sent to the authorized Telegram chat.")
            except Exception:
                self.bot.reply_to(message, "System error while processing the request.")

    def start_listening(self):
        if not self._stop_event.is_set():
            self.bot.polling(non_stop=True)

    def run_in_background(self):
        if self._thread is not None and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self.start_listening,
            name="ENIGM0-TelegramBridge",
            daemon=True,
        )
        self._thread.start()
        print("[*] Mobile Bridge is listening for the configured Telegram chat.")

    def stop(self):
        """Stop Telegram polling and verify that its worker exits."""
        self._stop_event.set()

        try:
            self.bot.stop_polling()
        except Exception as exc:
            print(f"[!] Telegram polling shutdown warning: {exc}")

        thread = self._thread

        if thread is not None and thread.is_alive():
            thread.join(timeout=30)

        if thread is not None and thread.is_alive():
            raise TimeoutError(
                "Telegram Bridge worker did not stop within 30 seconds."
            )
        self._thread = None
        print("[*] Telegram Bridge stopped.")
        return True