import re
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def read(relpath):
    return (REPO_ROOT / relpath).read_text(encoding="utf-8")


class PythonFloorTest(unittest.TestCase):
    def test_running_interpreter_is_at_least_310(self):
        self.assertGreaterEqual(sys.version_info[:2], (3, 10))

    def test_pyproject_declares_requires_python_310_or_newer(self):
        match = re.search(r'requires-python\s*=\s*"([^"]+)"', read("pyproject.toml"))
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), ">=3.10")

    def test_pyproject_pins_match_requirements_txt(self):
        requirements = {
            line.strip()
            for line in read("requirements.txt").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        block = re.search(r"dependencies\s*=\s*\[(.*?)\]", read("pyproject.toml"), re.S)
        self.assertIsNotNone(block)
        declared = set(re.findall(r'"([^"]+)"', block.group(1)))
        self.assertEqual(declared, requirements)

    def test_ci_matrix_covers_every_minor_from_310_to_latest(self):
        ci = read(".github/workflows/ci.yml")
        block = re.search(r"python-version:\s*\[([^\]]+)\]", ci)
        self.assertIsNotNone(block)
        versions = set(re.findall(r"'([^']+)'", block.group(1)))
        self.assertEqual(versions, {"3.10", "3.11", "3.12", "3.13", "3.14"})


if __name__ == "__main__":
    unittest.main()
