import edge_tts
import asyncio
import pygame
import os
import uuid
import threading

class NeuralVoice:
    _speak_lock = threading.Lock()
    def __init__(self):
        self.voice_model = "en-GB-RyanNeural" 
        print("[*] Neural Voice Engine (Cloud TTS) Initialized.")

    async def _generate_audio(self, text, filepath):
        """Asynchronously contacts the cloud to generate the audio file."""
        communicate = edge_tts.Communicate(text, self.voice_model, rate="+10%")
        await communicate.save(filepath)

    def speak(self, text):
        """Serialize speech generation and playback across voice instances."""
        with self._speak_lock:
            self._speak_serialized(text)

    def _speak_serialized(self, text):
        """Generate and play speech with guaranteed resource cleanup."""
        print(f"\nEnigm0: {text}")

        unique_audio_file = (
            f"./senses/temp_speech_{uuid.uuid4().hex[:6]}.mp3"
        )

        try:
            # This is a synchronous method. Never block an active event loop.
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                pass
            else:
                raise RuntimeError(
                    "NeuralVoice.speak() cannot run on an active "
                    "event-loop thread. Use asyncio.to_thread()."
                )

            asyncio.run(
                self._generate_audio(text, unique_audio_file)
            )

            pygame.mixer.init()
            pygame.mixer.music.load(unique_audio_file)
            pygame.mixer.music.play()

            clock = pygame.time.Clock()

            while pygame.mixer.music.get_busy():
                clock.tick(10)

        finally:
            # Clean up mixer resources even when generation or playback fails.
            try:
                pygame.mixer.music.stop()
            except Exception:
                pass

            try:
                pygame.mixer.music.unload()
            except Exception:
                pass

            try:
                pygame.mixer.quit()
            except Exception:
                pass

            try:
                os.remove(unique_audio_file)
            except FileNotFoundError:
                pass
            except OSError as exc:
                print(f"[!] Temporary speech cleanup failed: {exc}")

# Quick test block
if __name__ == "__main__":
    voice = NeuralVoice()
    voice.speak("System bridge diagnostic successful.")