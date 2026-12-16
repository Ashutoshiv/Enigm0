import sys
import unittest
from unittest.mock import patch

import master


class MasterExecutorSafetyTests(unittest.TestCase):
    def test_type_executor_is_disabled_without_loading_pyautogui(self):
        with patch.dict(sys.modules, {"pyautogui": None}):
            result = master._execute_action("type", "must not be typed")

        self.assertIn("disabled", result.lower())
        self.assertIn("destination window", result.lower())


if __name__ == "__main__":
    unittest.main()
