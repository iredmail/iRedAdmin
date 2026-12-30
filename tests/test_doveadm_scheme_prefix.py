"""Regression tests for removing Dovecot password scheme prefixes."""

import ast
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
IREDPWD = ROOT / "libs/iredpwd.py"


class FakePopen:
    def __init__(self, stdout):
        self.stdout = stdout

    def communicate(self):
        return self.stdout, None


class FakeSubprocess:
    PIPE = object()

    def __init__(self, stdout):
        self.stdout = stdout

    def Popen(self, args, stdout):
        return FakePopen(self.stdout)


def load_generate(stdout):
    tree = ast.parse(IREDPWD.read_text(encoding="utf-8"), filename=str(IREDPWD))
    func = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "generate_password_with_doveadmpw"
    )
    module = ast.Module(body=[func], type_ignores=[])
    namespace = {
        "subprocess": FakeSubprocess(stdout),
        "settings": SimpleNamespace(
            HASHES_WITHOUT_PREFIXED_PASSWORD_SCHEME=["CRAM-MD5"]
        ),
        "generate_ssha_password": lambda p: "SSHA-FALLBACK",
    }
    exec(compile(module, str(IREDPWD), "exec"), namespace)
    return namespace["generate_password_with_doveadmpw"]


class DoveadmSchemePrefixTest(unittest.TestCase):
    def test_preserves_hash_character_matching_scheme(self):
        generate = load_generate(b"{CRAM-MD5}5abc\n")

        self.assertEqual(generate("CRAM-MD5", "secret-password"), "5abc")


if __name__ == "__main__":
    unittest.main()
