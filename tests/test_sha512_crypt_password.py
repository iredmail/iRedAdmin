import ast
import unittest
from pathlib import Path
from typing import Union

from passlib.hash import sha512_crypt

ROOT = Path(__file__).resolve().parents[1]
IRDPWD_PATH = ROOT / "libs/iredpwd.py"
VALID_HASH = sha512_crypt.hash("correct")


def load_password_verifiers():
    tree = ast.parse(IRDPWD_PATH.read_text(encoding="utf-8"), filename=str(IRDPWD_PATH))
    names = {"verify_sha512_crypt_password", "verify_password_hash"}
    functions = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in names
    ]
    namespace = {
        "Union": Union,
        "sha512_crypt": sha512_crypt,
    }
    for name in (
        "verify_md5_password",
        "verify_ssha_password",
        "verify_ssha512_password",
        "verify_bcrypt_password",
        "verify_password_with_doveadmpw",
        "verify_sha512_password",
        "verify_plain_md5_password",
        "verify_cram_md5_password",
        "verify_ntlm_password",
    ):
        namespace[name] = lambda *args: False

    module = ast.Module(body=functions, type_ignores=[])
    exec(compile(module, str(IRDPWD_PATH), "exec"), namespace)
    return namespace["verify_password_hash"], namespace["verify_sha512_crypt_password"]


class Sha512CryptPasswordTest(unittest.TestCase):
    def setUp(self):
        self.verify_password_hash, self.verify_sha512_crypt_password = load_password_verifiers()

    def test_uppercase_prefix(self):
        self.assertTrue(self.verify_password_hash("{SHA512-CRYPT}" + VALID_HASH, "correct"))

    def test_lowercase_and_mixed_case_prefixes(self):
        for prefix in ("{sha512-crypt}", "{Sha512-Crypt}"):
            with self.subTest(prefix=prefix):
                self.assertTrue(self.verify_password_hash(prefix + VALID_HASH, "correct"))

    def test_bytes_hash(self):
        challenge = ("{SHA512-CRYPT}" + VALID_HASH).encode()
        self.assertTrue(self.verify_sha512_crypt_password(challenge, "correct"))

    def test_wrong_password(self):
        self.assertFalse(self.verify_password_hash("{SHA512-CRYPT}" + VALID_HASH, "wrong"))

    def test_malformed_hashes_return_false(self):
        for challenge in ("garbage", "$6$", "$6$abcdefgh"):
            with self.subTest(challenge=challenge):
                self.assertFalse(
                    self.verify_password_hash("{SHA512-CRYPT}" + challenge, "correct")
                )

    def test_unrelated_prefix_is_not_sent_to_sha512_crypt(self):
        self.assertFalse(self.verify_password_hash("{PLAIN}correct", "incorrect"))


if __name__ == "__main__":
    unittest.main()
