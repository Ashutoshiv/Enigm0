
import os
import sys
import time
import json
import threading
import subprocess
import uuid
import io

from dotenv import load_dotenv
from skills.security.execution_gateway import ActionExecutionGateway

from skills.security.instance_lock import (
    acquire_instance_lock,
    release_instance_lock,
)
from skills.security.background_services import (
    stop_background_services as stop_services,
)

class LazyAssistantMemory:
    """Load the persistent memory backend only when memory is first used."""

    def __init__(self):
        self._backend = None
        self._load_error = None
        self._lock = threading.Lock()

    def _get_backend(self):
        if self._backend is not None:
            return self._backend
        if self._load_error is not None:
            return None
        with self._lock:
            if self._backend is not None:
                return self._backend
            if self._load_error is not None:
                return None
            try:
                from brain.memory import AssistantMemory
                self._backend = AssistantMemory()
            except Exception as exc:
                self._load_error = str(exc)
                print(f"[!] Persistent memory unavailable: {exc}")
        return self._backend

    def recall_memory(self, query):
        backend = self._get_backend()
        if backend is None:
            return ""
        try:
            return backend.recall_memory(query)
        except Exception as exc:
            print(f"[!] Memory recall failed: {exc}")
            return ""

    def memorize(self, fact):
        backend = self._get_backend()
        if backend is None:
            return "Persistent memory is unavailable; nothing was saved."
        try:
            backend.store_memory(fact)
            return "Fact saved to persistent memory."
        except Exception as exc:
            return f"Memory write failed; nothing was confirmed saved: {exc}"


memory_core = LazyAssistantMemory()


# --- ENVIRONMENT AND LAZY COMPONENT INITIALIZATION ---
load_dotenv()

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_ALLOWED_CHAT_ID = os.getenv(
    "TELEGRAM_ALLOWED_CHAT_ID", ""
).strip()
TELEGRAM_ALLOWED_USER_ID = os.getenv(
    "TELEGRAM_ALLOWED_USER_ID", ""
).strip()

_client = None
_ai_provider = None
_voice_engine = None
_vision_core = None
_omni_logger = None
_telegram_bridge = None

_client_lock = threading.Lock()
_ai_provider_lock = threading.Lock()
_voice_lock = threading.Lock()
_vision_lock = threading.Lock()
_logger_lock = threading.Lock()


def get_ai_provider():
    """Initialize the selected text-generation provider on first use."""
    global _ai_provider

    if _ai_provider is not None:
        return _ai_provider

    with _ai_provider_lock:
        if _ai_provider is None:
            from brain.llm_provider import create_provider
            _ai_provider = create_provider()

    return _ai_provider


def get_groq_client():
    """Initialize Groq lazily for the optional Whisper speech-transcription path."""
    global _client

    if _client is not None:
        return _client

    with _client_lock:
        if _client is None:
            if not GROQ_API_KEY:
                raise RuntimeError(
                    "GROQ_API_KEY is missing. Configure it in the environment."
                )

            from groq import Groq
            _client = Groq(api_key=GROQ_API_KEY)

    return _client


def get_voice_engine():
    """Initialize speech output only when speech is requested."""
    global _voice_engine

    if _voice_engine is not None:
        return _voice_engine

    with _voice_lock:
        if _voice_engine is None:
            from senses.voice import NeuralVoice
            _voice_engine = NeuralVoice()

    return _voice_engine


def get_vision_core():
    """Initialize screen analysis only when explicitly requested."""
    global _vision_core

    if _vision_core is not None:
        return _vision_core

    with _vision_lock:
        if _vision_core is None:
            from brain.vision import AssistantVision
            _vision_core = AssistantVision()

    return _vision_core


def get_omni_logger():
    """Create the optional logger only when explicitly enabled."""
    global _omni_logger

    enabled = (
        os.getenv("ENIGM0_ENABLE_OMNI_LOGGER", "false")
        .strip()
        .lower() == "true"
    )

    if not enabled:
        return None

    if _omni_logger is not None:
        return _omni_logger

    with _logger_lock:
        if _omni_logger is None:
            from senses.omni_logger import OmniLogger
            _omni_logger = OmniLogger(enabled=True)

    return _omni_logger

# Global Chat History for Deep Sleep Synthesis
active_chat_history = []

def speak(text):
    """Global speak function accessible by UI and modules."""
    get_voice_engine().speak(text)
# --- THE EARS (Hardware Wake Word) ---

def _configure_tflite_runtime():
    """Use TensorFlow Lite as a fallback only when TFLite Runtime is absent."""
    import importlib
    import types

    try:
        importlib.import_module("tflite_runtime.interpreter")
        return
    except ImportError:
        pass

    try:
        tflite = importlib.import_module("tensorflow.lite")

        tflite_runtime = types.ModuleType("tflite_runtime")
        tflite_runtime.interpreter = tflite

        sys.modules["tflite_runtime"] = tflite_runtime
        sys.modules["tflite_runtime.interpreter"] = tflite

        print("[*] TFLite compatibility fallback enabled using TensorFlow.")

    except ImportError:
        pass


def wait_for_wake_word(stop_event=None):
    """Detect the wake word locally with non-blocking audio cancellation."""
    import queue

    if stop_event is None:
        stop_event = threading.Event()

    if stop_event.is_set():
        return False

    audio = None
    mic_stream = None
    audio_queue = queue.Queue(maxsize=8)

    try:
        _configure_tflite_runtime()

        from openwakeword.model import Model
        import pyaudio
        import numpy as np

        if stop_event.is_set():
            return False

        print("\n[Zzz...] Loading OpenWakeWord Model...")
        oww_model = Model(wakeword_models=["hey_jarvis"])

        if stop_event.is_set():
            return False

        audio = pyaudio.PyAudio()

        def audio_callback(in_data, frame_count, time_info, status):
            if stop_event.is_set():
                return (None, pyaudio.paComplete)

            try:
                audio_queue.put_nowait(in_data)
            except queue.Full:
                # Drop the oldest frame to keep inference latency bounded.
                try:
                    audio_queue.get_nowait()
                except queue.Empty:
                    pass

                try:
                    audio_queue.put_nowait(in_data)
                except queue.Full:
                    pass

            return (None, pyaudio.paContinue)

        mic_stream = audio.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=16000,
            input=True,
            frames_per_buffer=1280,
            stream_callback=audio_callback,
            start=False,
        )

        if stop_event.is_set():
            return False

        mic_stream.start_stream()

        print(
            "\n[Zzz...] Hardware Ghost Loop Active. "
            "Say 'Hey Jarvis' to wake me..."
        )

        while not stop_event.is_set():
            try:
                pcm = audio_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if stop_event.is_set():
                return False

            audio_data = np.frombuffer(pcm, dtype=np.int16)
            prediction = oww_model.predict(audio_data)

            for model_name, score in prediction.items():
                if stop_event.is_set():
                    return False

                if score > 0.35:
                    print("\n[!] WAKE WORD DETECTED [!]")
                    return True

        return False

    except Exception as exc:
        if stop_event.is_set():
            return False

        print(f"[!] OpenWakeWord Error: {exc}")
        return _fallback_wake_word(stop_event)

    finally:
        if mic_stream is not None:
            try:
                if mic_stream.is_active():
                    mic_stream.stop_stream()
            except Exception:
                pass

            try:
                mic_stream.close()
            except Exception:
                pass

        if audio is not None:
            try:
                audio.terminate()
            except Exception:
                pass

def _fallback_wake_word(stop_event=None):
    """Fallback wake-word detection with bounded microphone waits."""
    if stop_event is None:
        stop_event = threading.Event()

    if stop_event.is_set():
        return False

    try:
        import speech_recognition as sr

        recognizer = sr.Recognizer()
        recognizer.operation_timeout = 5

        with sr.Microphone() as source:
            if stop_event.is_set():
                return False

            recognizer.adjust_for_ambient_noise(source, duration=1)

            print(
                "\n[Zzz...] Ghost Loop Active (Google API). "
                "Waiting for 'Jarvis'..."
            )

            while not stop_event.is_set():
                try:
                    audio = recognizer.listen(
                        source,
                        timeout=1,
                        phrase_time_limit=3,
                    )

                    if stop_event.is_set():
                        return False

                    text = recognizer.recognize_google(audio).lower()

                    if stop_event.is_set():
                        return False

                    if "jarvis" in text:
                        return True

                except sr.WaitTimeoutError:
                    continue

                except sr.UnknownValueError:
                    continue

                except sr.RequestError as exc:
                    print(
                        f"[!] Wake-word recognition service error: {exc}"
                    )
                    stop_event.wait(2)

    except ImportError as exc:
        print(f"[!] SpeechRecognition dependency unavailable: {exc}")
        return False

    except Exception as exc:
        if not stop_event.is_set():
            print(f"[!] Fallback wake-word error: {exc}")

    return False


def listen_for_command(stop_event=None):
    """Capture and transcribe one command, with cooperative cancellation."""

    if stop_event is not None and stop_event.is_set():
        return ""

    import speech_recognition as sr

    recognizer = sr.Recognizer()
    recognizer.pause_threshold = 0.8
    recognizer.dynamic_energy_threshold = True

    try:
        with sr.Microphone() as source:
            if stop_event is not None and stop_event.is_set():
                return ""

            print("\n[>>>] J.A.R.V.I.S. IS LISTENING... [<<<]")
            recognizer.adjust_for_ambient_noise(source, duration=0.5)

            if stop_event is not None and stop_event.is_set():
                return ""

            audio = recognizer.listen(
                source,
                timeout=5,
                phrase_time_limit=15,
            )

            if stop_event is not None and stop_event.is_set():
                return ""

            print("[*] Processing audio in RAM with Whisper-Large-v3...")

            wav_data = audio.get_wav_data()
            audio_file = io.BytesIO(wav_data)
            audio_file.name = "speech.wav"

            if stop_event is not None and stop_event.is_set():
                return ""

            transcription = get_groq_client().audio.transcriptions.create(
                file=audio_file,
                model=GROQ_STT_MODEL,
                prompt=(
                    "The user is speaking to their highly intelligent AI "
                    "assistant J.A.R.V.I.S. Filter out background noise "
                    "and ignore TV sounds."
                ),
                temperature=0.0,
                language="en",
            )

            if stop_event is not None and stop_event.is_set():
                return ""

            text = transcription.text.strip()
            print(f"[User]: {text}")
            active_chat_history.append(f"User: {text}")
            return text

    except (sr.WaitTimeoutError, sr.UnknownValueError):
        return ""
    except Exception as exc:
        if stop_event is not None and stop_event.is_set():
            return ""

        print(f"[!] Audio Processing Error: {exc}")
        return ""


# --- THE BRAIN (Configurable Provider Adapter) ---
# ... existing code ...
def _build_chat_messages(user_command, history, system_instruction):
    """Build model messages from one conversation history."""
    messages = [{"role": "system", "content": system_instruction}]

    for msg in history[-10:]:
        if msg.startswith("User:"):
            clean_msg = msg.replace("User:", "", 1).strip()

            if clean_msg != user_command.strip():
                messages.append({
                    "role": "user",
                    "content": clean_msg,
                })

        elif msg.startswith("JARVIS:"):
            messages.append({
                "role": "assistant",
                "content": msg.replace("JARVIS:", "", 1).strip(),
            })

    messages.append({
        "role": "user",
        "content": user_command,
    })

    return messages

def ask_local_ai(user_command, chat_history=None):
    history = (
        active_chat_history
        if chat_history is None
        else chat_history
    )

    # Retrieve relevant memory lazily for the current request.
    past_context = memory_core.recall_memory(user_command)


    system_instruction = (
        "You are J.A.R.V.I.S., a hyper-intelligent, autonomous AI assistant. "
        "Analyze the user's intent and respond ONLY with a valid JSON object containing an 'action' and a 'target'. "
        "Valid actions: 'open', 'remember', 'chat', 'vision', 'api', 'cyber', or 'cve'. "
        "Rules: "
        "1. SCREEN CONTROL: action='vision' only to inspect the screen after explicit approval. Do not automate clicks or keystrokes. "
        "2. PC AUTOMATION OR CODING TASKS: explain the request using action='chat'; do not generate or execute agent code. "
        "3. OPENING A BRAND NEW WEBSITE OR APP: action='open', target='www.url.com' or 'app_name'. (Do NOT use this to interact with a page already open). "
        "4. SOURCE-CODE MODIFICATION: explain that self-editing is disabled pending a reviewed patch workflow. "
        "5. Live Crypto Price: action='api', target='crypto:<coin_name>'. "
        "6. Live Weather: action='api', target='weather:<city_name>'. "
        "7. General Web Search: action='api', target='search:<query>'. "
        "8. Look at screen/What do you see: action='vision', target=the user's question. "
        "9. CYBERSECURITY/HACKING CONCEPTS (OWASP/MITRE): action='cyber', target=question. "
        "10. SPECIFIC VULNERABILITIES (NVD/CVSS): action='cve', target=query. "
        "11. General Conversation / Advice: action='chat', target=your intelligent, conversational response. Do not select agent/evolve: those operations are disabled until a reviewed sandbox is available. "
        "12. TYPING: keyboard automation is unsupported; do not issue a 'type' action. "
        f"Relevant permanent memory: {past_context}"
    )
    
    try:
        # --- PROPER MEMORY INJECTION ---
        # Build the message chain starting with the system prompt
        messages_to_send = _build_chat_messages(
            user_command,
            history,
            system_instruction,
        )

        raw_response = get_ai_provider().generate_text(
            messages_to_send,
            temperature=0.3,
            json_mode=True,
        )
        result = json.loads(raw_response)
        if (
            not isinstance(result, dict)
            or not isinstance(result.get("action"), str)
            or not isinstance(result.get("target"), str)
        ):
            raise ValueError("AI provider returned an invalid action decision.")
        return result
    except Exception as e:
        print(f"[!] Brain Error: {e}")
        return {"action": "chat", "target": "I encountered an error in my neural routing system."}

# --- THE HANDS (SECURITY-GATED EXECUTION ENGINE) ---

def _execute_action(action, target):
    """Execute only the action already cleared by ActionExecutionGateway."""

    if action == "api":
        from skills.api_tools import route_api_request
        return route_api_request(target)

    if action == "agent":
        return "Agent execution is disabled until a constrained Linux sandbox is implemented."

    if action == "evolve":
        return "Self-modification is disabled until proposed edits can be reviewed and safely applied."

    if action == "vision":
        try:
            return get_vision_core().analyze_screen(target)
        except Exception as exc:
            print(f"[!] Vision module unavailable: {exc}")
            return "My vision module is offline."

    if action == "cyber":
        from brain.cyber_search import search_threat_intelligence

        intel_data = search_threat_intelligence(target)
        analysis_prompt = (
            f"The user asked: '{target}'. Using ONLY this raw intelligence, "
            f"provide a professional ENIGM0 summary: {intel_data}"
        )
        return get_ai_provider().generate_text(
            [{"role": "user", "content": analysis_prompt}],
            temperature=0.3,
        )

    if action == "cve":
        from brain.cve_bridge import search_nvd_database

        cve_data = search_nvd_database(target)
        analysis_prompt = (
            f"The user asked: '{target}'. Using ONLY this raw database info, "
            f"summarize the vulnerability, severity score, and impact. Data: {cve_data}"
        )
        return get_ai_provider().generate_text(
            [{"role": "user", "content": analysis_prompt}],
            temperature=0.2,
        )

    if action == "chat":
        return target

    if action == "remember":
        return memory_core.memorize(target)

    if action == "type":
        return (
            "Typing is disabled until ENIGM0 can verify and bind approval "
            "to the destination window."
        )

    if action == "open":
        return "Application and website launches must use the approved Linux desktop adapter."

    return "Blocked: no executor is registered for this action."

# The gateway is the only path from model decisions to host-side actions.
execution_gateway = ActionExecutionGateway(_execute_action)


def execute_command(
    ai_response,
    origin="internal",
    include_metadata=False,
    chat_history=None,
):
    outcome = execution_gateway.execute(ai_response, origin=origin)

    history = (
        active_chat_history
        if chat_history is None
        else chat_history
    )

    if outcome.message:
        history.append(f"JARVIS: {outcome.message}")

    return outcome.to_dict() if include_metadata else outcome.message


def list_pending_approvals():
    return execution_gateway.list_pending()


def approve_action(ticket_id):
    return execution_gateway.approve(ticket_id)


def reject_action(ticket_id):
    return execution_gateway.reject(ticket_id)


# --- DEEP SLEEP SYNTHESIS (Self-Learning) ---
def synthesize_memory():
    global active_chat_history
    if len(active_chat_history) < 2:
        return
    
    print("[*] Initiating Deep Sleep Synthesis...")
    history_text = "\n".join(active_chat_history)
    prompt = (
        "You are J.A.R.V.I.S.'s memory architect. Read the following conversation and extract ONLY new, permanent facts about the user "
        "(preferences, goals, ongoing problems, name, occupation). If nothing important was said, output 'NONE'. "
        f"Conversation:\n{history_text}"
    )
    
    try:
        facts = get_ai_provider().generate_text(
            [{"role": "user", "content": prompt}],
            temperature=0.1,
        ).strip()
        if facts != "NONE" and facts != "":
            print(f"[*] Synthesis Complete. Submitting candidate facts for user approval.")
            outcome = execution_gateway.execute(
                {"action": "remember", "target": facts},
                origin="memory_synthesis",
            )
            print(f"[*] Memory approval state: {outcome.status} — {outcome.message}")
        else:
            print("[*] Synthesis Complete. No new permanent data detected.")
    except Exception as e:
        print(f"[!] Synthesis Error: {e}")
        
    active_chat_history = []

# --- BACKGROUND SERVICES ---

def start_background_services():
    """Start explicitly configured optional background integrations."""
    global _telegram_bridge

    try:
        logger = get_omni_logger()

        if logger is not None:
            logger.start()

    except Exception as exc:
        print(f"[!] Omni-Logger failed to start: {exc}")


    telegram_enabled = (
        os.getenv("ENIGM0_ENABLE_TELEGRAM", "false")
        .strip()
        .lower() == "true"
    )

    if not telegram_enabled:
        print(
            "[*] Telegram Bridge disabled. "
            "Set ENIGM0_ENABLE_TELEGRAM=true to opt in."
        )

    elif not TELEGRAM_BOT_TOKEN:
        print(
            "[!] Telegram Bridge enabled but TELEGRAM_BOT_TOKEN is missing."
        )

    elif not TELEGRAM_ALLOWED_CHAT_ID or not TELEGRAM_ALLOWED_USER_ID:
        print(
            "[!] Telegram Bridge disabled: set both "
            "TELEGRAM_ALLOWED_CHAT_ID and TELEGRAM_ALLOWED_USER_ID "
            "to your private chat ID and your numeric Telegram user ID."
        )

    else:
        try:
            if _telegram_bridge is None:
                from senses.mobile_bridge import TelegramBridge

                _telegram_bridge = TelegramBridge(
                    TELEGRAM_BOT_TOKEN,
                    ask_local_ai,
                    lambda decision: execute_command(
                        decision,
                        origin="telegram",
                    ),
                    authorized_chat_id=TELEGRAM_ALLOWED_CHAT_ID,
                    authorized_user_id=TELEGRAM_ALLOWED_USER_ID,
                )

            _telegram_bridge.run_in_background()
            print(
                "[*] Mobile Bridge Online. "
                "Telegram bot listening in background."
            )

        except Exception as exc:
            print(f"[!] Mobile Bridge failed to start: {exc}")



# --- MAIN LOOP (Terminal Fallback) ---

def main():
    """Run ENIGM0's interactive terminal assistant."""
    start_background_services()

    speak("System is online. Master core operational.")

    stop_event = threading.Event()
    shutdown_commands = {
        "stop",
        "shut down",
        "sleep",
        "exit",
        "terminate",
        "goodbye",
    }
    try:
        while not stop_event.is_set():
            if not wait_for_wake_word(stop_event=stop_event):
                continue

            if stop_event.is_set():
                break

            speak("I am here, sir.")
            is_active_session = True

            while is_active_session and not stop_event.is_set():
                command = listen_for_command(stop_event=stop_event)

                if stop_event.is_set():
                    break

                if not command:
                    print(
                        "\n[*] Conversation paused. "
                        "Archiving data and returning to standby."
                    )
                    speak("Archiving session data. I will be on standby.")
                    synthesize_memory()
                    is_active_session = False
                    continue

                if command.strip().lower() in shutdown_commands:
                    speak("Shutting down the central nervous system. Goodbye, sir.")
                    stop_event.set()
                    break

                print(f"[*] Analyzing Command: {command}")

                ai_decision = ask_local_ai(command)
                result_message = execute_command(
                    ai_decision,
                    origin="terminal",
                )
                speak(result_message)

    finally:
        print("[*] Terminal assistant loop stopped.")

def stop_background_services():
    """Stop optional integrations and retain references to failed services."""
    global _telegram_bridge, _omni_logger

    errors = stop_services(
        telegram_bridge=_telegram_bridge,
        omni_logger=_omni_logger,
    )

    if "telegram" not in errors:
        _telegram_bridge = None

    if "omni_logger" not in errors:
        _omni_logger = None

    return errors

if __name__ == "__main__":
    lock_acquired = False

    try:
        acquire_instance_lock()
        lock_acquired = True
        main()

    except KeyboardInterrupt:
        print("\n[!] ENIGM0 terminal session interrupted.")

    except Exception as exc:
        print(f"[!] ENIGM0 failed: {exc}")
        raise

    finally:
        if lock_acquired:
            shutdown_errors = {}

            try:
                shutdown_errors = stop_background_services()
            except Exception as exc:
                shutdown_errors["background_services"] = str(exc)

            if shutdown_errors:
                print(
                    "[!] Background services did not stop cleanly: "
                    f"{shutdown_errors}"
                )
                print(
                    "[!] Instance lock retained until process exit."
                )
            else:
                release_instance_lock()
                print("[*] ENIGM0 instance lock released.")