import base64
import io

import pyautogui
import requests
from PIL import ImageGrab, ImageDraw


class AssistantVision:
    """On-demand screen analysis. No background screenshot thread is started."""

    def __init__(self):
        self.latest_frame = None
        self.is_watching = False
        print("[*] Vision Core initialized. Screen capture is on-demand only.")

    def _capture_frame(self):
        frame = ImageGrab.grab()
        try:
            mx, my = pyautogui.position()
            draw = ImageDraw.Draw(frame)
            radius = 40
            draw.ellipse(
                (mx - radius, my - radius, mx + radius, my + radius),
                outline="red",
                width=6,
            )
        except Exception:
            pass
        self.latest_frame = frame
        return frame

    @staticmethod
    def _encode_frame(frame):
        buffer = io.BytesIO()
        frame.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode("utf-8")

    def analyze_screen(self, query):
        """Capture exactly one frame when called by the approved execution gateway."""
        try:
            frame = self._capture_frame()
            base64_image = self._encode_frame(frame)
        except Exception as exc:
            return f"Screen capture is unavailable: {exc}"

        enhanced_query = (
            f"{query} (The user's mouse cursor may be highlighted by a red circle. "
            "Focus on the relevant visible area.)"
        )
        payload = {
            "model": "llava",
            "prompt": enhanced_query,
            "images": [base64_image],
            "stream": False,
        }

        print("[*] Processing the user-approved screen capture through LLaVA...")
        try:
            response = requests.post(
                "http://localhost:11434/api/generate",
                json=payload,
                timeout=60,
            )
            if response.status_code == 200:
                result = response.json()
                return result.get("response", "Vision returned an empty response.")
            return "My vision processing failed to return a result."
        except Exception as exc:
            return f"Vision Core Error: {exc}"


if __name__ == "__main__":
    vision = AssistantVision()
    print(vision.analyze_screen("Describe what is visible on my screen."))
