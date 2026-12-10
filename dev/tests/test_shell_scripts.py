"""Run shell test scripts via pytest."""
import subprocess
import unittest
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent


class ShellScriptTests(unittest.TestCase):
    def test_load_ci_sh(self):
        """Run load/ci shell tests."""
        result = subprocess.run(
            ["bash", str(TEST_DIR / "test_load_ci.sh")],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True
        )
        if result.returncode != 0:
            self.fail(f"test_load_ci.sh failed:\n{result.stdout}\n{result.stderr}")

    def test_design_detect_sh(self):
        """Run the design detector shell tests (they were not run by any suite before v4.69.2)."""
        result = subprocess.run(["bash", str(TEST_DIR / "test_design_detect.sh")], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True)
        if result.returncode != 0:
            self.fail(f"test_design_detect.sh failed:\n{result.stdout}\n{result.stderr}")


if __name__ == "__main__":
    unittest.main()
