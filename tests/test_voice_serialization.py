
"""Hardware-free tests for serialized NeuralVoice playback."""

import asyncio
import importlib
import sys
import threading
import types
import unittest
from unittest.mock import Mock, patch
from unittest.mock import AsyncMock, Mock, patch


fake_edge_tts = types.ModuleType("edge_tts")
fake_pygame = types.ModuleType("pygame")

with patch.dict(
    sys.modules,
    {
        "edge_tts": fake_edge_tts,
        "pygame": fake_pygame,
    },
):
    voice_module = importlib.import_module("senses.voice")


class VoiceSerializationTests(unittest.TestCase):
    def test_speech_is_serialized_across_voice_instances(self):
        first_voice = voice_module.NeuralVoice()
        second_voice = voice_module.NeuralVoice()

        first_entered = threading.Event()
        release_first = threading.Event()
        second_attempting = threading.Event()
        second_entered = threading.Event()

        def first_operation(text):
            first_entered.set()
            if not release_first.wait(timeout=3):
                raise TimeoutError("First speech operation was not released.")

        def second_operation(text):
            second_entered.set()

        first_thread = threading.Thread(
            target=first_voice.speak,
            args=("First speech",),
            daemon=True,
        )

        def run_second():
            second_attempting.set()
            second_voice.speak("Second speech")

        second_thread = threading.Thread(
            target=run_second,
            daemon=True,
        )

        try:
            with (
                patch.object(
                    first_voice,
                    "_speak_serialized",
                    side_effect=first_operation,
                ),
                patch.object(
                    second_voice,
                    "_speak_serialized",
                    side_effect=second_operation,
                ),
            ):
                first_thread.start()
                self.assertTrue(first_entered.wait(timeout=1))

                second_thread.start()
                self.assertTrue(second_attempting.wait(timeout=1))

                self.assertFalse(second_entered.wait(timeout=0.2))

                release_first.set()

                self.assertTrue(second_entered.wait(timeout=1))

        finally:
            release_first.set()
            first_thread.join(timeout=2)
            second_thread.join(timeout=2)

        self.assertFalse(first_thread.is_alive())
        self.assertFalse(second_thread.is_alive())
    def test_tts_failure_still_cleans_up_resources(self):
        voice = voice_module.NeuralVoice()
        fake_pygame = Mock()

        with (
            patch.object(voice_module, "pygame", fake_pygame),
            patch.object(
                voice,
                "_generate_audio",
                new=AsyncMock(side_effect=OSError("TTS failed")),
            ),
            patch.object(voice_module.os, "remove") as remove_mock,
        ):
            with self.assertRaisesRegex(OSError, "TTS failed"):
                voice.speak("Test TTS failure")

        fake_pygame.mixer.music.stop.assert_called_once()
        fake_pygame.mixer.music.unload.assert_called_once()
        fake_pygame.mixer.quit.assert_called_once()
        remove_mock.assert_called_once()

    def test_playback_failure_still_cleans_up_resources(self):
        voice = voice_module.NeuralVoice()
        fake_pygame = Mock()
        fake_pygame.mixer.music.load.side_effect = OSError(
            "Playback load failed"
        )

        with (
            patch.object(voice_module, "pygame", fake_pygame),
            patch.object(
                voice,
                "_generate_audio",
                new=AsyncMock(return_value=None),
            ),
            patch.object(voice_module.os, "remove") as remove_mock,
        ):
            with self.assertRaisesRegex(
                OSError,
                "Playback load failed",
            ):
                voice.speak("Test playback failure")

        fake_pygame.mixer.init.assert_called_once()
        fake_pygame.mixer.music.stop.assert_called_once()
        fake_pygame.mixer.music.unload.assert_called_once()
        fake_pygame.mixer.quit.assert_called_once()
        remove_mock.assert_called_once()

    def test_speak_rejects_active_event_loop_thread(self):
        voice = voice_module.NeuralVoice()
        fake_pygame = Mock()

        async def call_speak():
            with self.assertRaisesRegex(
                RuntimeError,
                "active event-loop thread",
            ):
                voice.speak("Test event loop protection")

        with (
            patch.object(voice_module, "pygame", fake_pygame),
            patch.object(voice_module.os, "remove") as remove_mock,
        ):
            asyncio.run(call_speak())

        fake_pygame.mixer.init.assert_not_called()
        fake_pygame.mixer.music.stop.assert_called_once()
        fake_pygame.mixer.music.unload.assert_called_once()
        fake_pygame.mixer.quit.assert_called_once()
        remove_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
