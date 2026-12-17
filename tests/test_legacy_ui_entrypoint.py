import builtins
import io
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch


LEGACY_ENTRYPOINT = (
    Path(__file__).resolve().parents[1] / "jarvis_ui.pyw"
)


class LegacyUIEntrypointTests(unittest.TestCase):
    def test_legacy_entrypoint_exits_with_supported_runtime_instructions(self):
        output = io.StringIO()
        original_import = builtins.__import__

        def guarded_import(name, *args, **kwargs):
            if name.split(".", 1)[0] in {"master", "customtkinter"}:
                self.fail(
                    f"Retired legacy UI must not import {name!r} or start "
                    "the execution runtime."
                )
            return original_import(name, *args, **kwargs)

        with patch("sys.stdout", output), patch(
            "builtins.__import__", side_effect=guarded_import
        ):
            with self.assertRaises(SystemExit) as raised:
                runpy.run_path(str(LEGACY_ENTRYPOINT), run_name="__main__")

        self.assertEqual(raised.exception.code, 2)
        message = output.getvalue()
        self.assertIn("legacy Tk interface", message)
        self.assertIn(".venv/bin/python api_server.py", message)
        self.assertIn("cd frontend && npm run dev", message)
        self.assertIn("shared API approval workflow", message)

    def test_legacy_entrypoint_has_no_forced_process_exit(self):
        source = LEGACY_ENTRYPOINT.read_text(encoding="utf-8")
        self.assertNotIn("os._exit", source)
        self.assertNotIn("threading.Thread", source)
        self.assertNotIn("import master", source)
        self.assertNotIn("import customtkinter", source)


if __name__ == "__main__":
    unittest.main()
