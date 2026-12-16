
import sys
import threading
import types
import unittest
from unittest.mock import patch

# Stub python-dotenv so tests don't require the runtime dependency.
dotenv_stub = types.ModuleType("dotenv")
dotenv_stub.load_dotenv = lambda *args, **kwargs: False

with patch.dict(sys.modules, {"dotenv": dotenv_stub}):
    import master


class VoiceCancellationTests(unittest.TestCase):
    def test_stopped_event_returns_without_loading_audio_dependencies(self):
        stop_event = threading.Event()
        stop_event.set()

        with patch.dict("sys.modules", {"speech_recognition": None}):
            result = master.listen_for_command(stop_event=stop_event)

        self.assertEqual(result, "")


    def test_missing_speech_recognition_returns_false(self):
        stop_event = threading.Event()

        with patch.dict(sys.modules, {"speech_recognition": None}):
            result = master._fallback_wake_word(stop_event=stop_event)

        self.assertFalse(result)

    def test_fallback_recognition_sets_five_second_operation_timeout(self):
        stop_event = threading.Event()
        captured = {}

        class FakeRecognizer:
            def __init__(self):
                self.operation_timeout = None

            def adjust_for_ambient_noise(self, source, duration):
                pass

            def listen(self, source, timeout, phrase_time_limit):
                return object()

            def recognize_google(self, audio):
                captured["timeout"] = self.operation_timeout
                stop_event.set()
                return "hello"

        class FakeMicrophone:
            def __enter__(self):
                return object()

            def __exit__(self, *args):
                return False

        fake_sr = types.ModuleType("speech_recognition")
        fake_sr.Recognizer = FakeRecognizer
        fake_sr.Microphone = FakeMicrophone
        fake_sr.WaitTimeoutError = type(
            "WaitTimeoutError", (Exception,), {}
        )
        fake_sr.UnknownValueError = type(
            "UnknownValueError", (Exception,), {}
        )
        fake_sr.RequestError = type(
            "RequestError", (Exception,), {}
        )

        with patch.dict(sys.modules, {"speech_recognition": fake_sr}):
            result = master._fallback_wake_word(stop_event=stop_event)

        self.assertFalse(result)
        self.assertEqual(captured["timeout"], 5)


    def test_stopped_wake_word_worker_skips_audio_initialization(self):
        stop_event = threading.Event()
        stop_event.set()

        with patch.object(master, "_configure_tflite_runtime") as configure:
            result = master.wait_for_wake_word(stop_event=stop_event)

        self.assertFalse(result)
        configure.assert_not_called()


    def test_wake_word_cancellation_closes_audio_resources(self):
        stop_event = threading.Event()
        captured = {}

        class FakeStream:
            def __init__(self):
                self.stopped = False
                self.closed = False

            def start_stream(self):
                # Simulate shutdown while waiting for microphone frames.
                stop_event.set()

            def is_active(self):
                return True

            def stop_stream(self):
                self.stopped = True

            def close(self):
                self.closed = True

        class FakeAudio:
            def __init__(self):
                self.terminated = False

            def open(self, **kwargs):
                captured["callback"] = kwargs["stream_callback"]
                captured["stream"] = FakeStream()
                return captured["stream"]

            def terminate(self):
                self.terminated = True

        fake_pyaudio = types.ModuleType("pyaudio")
        fake_pyaudio.paInt16 = 8
        fake_pyaudio.paContinue = 0
        fake_pyaudio.paComplete = 1
        fake_pyaudio.PyAudio = FakeAudio

        fake_numpy = types.ModuleType("numpy")

        fake_openwakeword = types.ModuleType("openwakeword")
        fake_openwakeword.__path__ = []

        fake_model_module = types.ModuleType("openwakeword.model")

        class FakeModel:
            def __init__(self, **kwargs):
                pass

        fake_model_module.Model = FakeModel

        fake_audio = FakeAudio()

        with (
            patch.object(master, "_configure_tflite_runtime"),
            patch.dict(
                sys.modules,
                {
                    "pyaudio": fake_pyaudio,
                    "numpy": fake_numpy,
                    "openwakeword": fake_openwakeword,
                    "openwakeword.model": fake_model_module,
                },
            ),
            patch.object(
                fake_pyaudio,
                "PyAudio",
                return_value=fake_audio,
            ),
        ):
            result = master.wait_for_wake_word(stop_event=stop_event)

        self.assertFalse(result)
        self.assertTrue(captured["stream"].stopped)
        self.assertTrue(captured["stream"].closed)
        self.assertTrue(fake_audio.terminated)

        callback_result = captured["callback"](
            b"",
            1280,
            None,
            0,
        )

        self.assertEqual(
            callback_result,
            (None, fake_pyaudio.paComplete),
        )

    def test_unset_event_does_not_skip_normal_listening(self):
        stop_event = threading.Event()

        with patch(
            "builtins.__import__",
            side_effect=ImportError(
                "Audio dependency intentionally unavailable"
            ),
        ):
            with self.assertRaises(ImportError):
                master.listen_for_command(stop_event=stop_event)


if __name__ == "__main__":
    unittest.main()
