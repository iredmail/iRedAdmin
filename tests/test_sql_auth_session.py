import ast
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
SQL_AUTH_PATH = ROOT / "libs/sqllib/auth.py"
MAIL_USER_ADMIN = "mail-admin@example.com"
SEPARATE_ADMIN = "admin@example.com"


class Record(dict):
    def __getattr__(self, name):
        return self[name]


class FakeSession(dict):
    def __init__(self):
        super().__init__(is_global_admin=False, logged=False)


class FakeConn:
    def __init__(self):
        self.admin = Record(
            password="{PLAIN}correct",
            language="en_US",
            settings="",
        )
        self.mail_user_admin = Record(
            password="{PLAIN}correct",
            language="en_US",
            isadmin=1,
            isglobaladmin=1,
            settings="",
        )

    def select(self, table, **kwargs):
        username = kwargs.get("vars", {}).get("username")
        if table == "admin" and username == SEPARATE_ADMIN:
            return [self.admin]
        if table == "mailbox" and username == MAIL_USER_ADMIN:
            return [self.mail_user_admin]
        if table == "domain_admins" and username == SEPARATE_ADMIN:
            return [Record(domain="ALL")]
        return []


def load_auth(session):
    web = SimpleNamespace(
        ctx=SimpleNamespace(ip="192.0.2.10"),
        config=SimpleNamespace(session_parameters={}),
        safestr=lambda value: value,
    )
    namespace = {
        "web": web,
        "settings": SimpleNamespace(
            default_language="en_US",
            LOCAL_TIMEZONE="GMT",
            SESSION_IGNORE_CHANGE_IP=False,
        ),
        "iredutils": SimpleNamespace(
            is_email=lambda username: True,
            is_allowed_global_admin_login_ip=lambda client_ip: True,
        ),
        "iredpwd": SimpleNamespace(
            verify_password_hash=lambda hash_value, password: hash_value == "{PLAIN}" + password,
        ),
        "TIMEZONES": {},
        "sqlutils": SimpleNamespace(account_settings_string_to_dict=lambda value: {}),
        "session": session,
    }
    tree = ast.parse(SQL_AUTH_PATH.read_text(encoding="utf-8"), filename=str(SQL_AUTH_PATH))
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "auth"
    )
    module = ast.Module(body=[function], type_ignores=[])
    exec(compile(module, str(SQL_AUTH_PATH), "exec"), namespace)
    return namespace["auth"]


class SqlAuthSessionTest(unittest.TestCase):
    def setUp(self):
        self.session = FakeSession()
        self.auth = load_auth(self.session)
        self.conn = FakeConn()

    def login(self, username, password, verify_password=False):
        return self.auth(
            conn=self.conn,
            username=username,
            password=password,
            account_type="admin",
            verify_password=verify_password,
        )

    def test_failed_mail_user_login_does_not_set_session_flag(self):
        result = self.login(MAIL_USER_ADMIN, "wrong")

        self.assertEqual(result, (False, "INVALID_CREDENTIALS"))
        self.assertNotIn("admin_is_mail_user", self.session)
        self.assertFalse(self.session["logged"])

    def test_failed_mail_user_login_does_not_reject_next_admin_login(self):
        self.login(MAIL_USER_ADMIN, "wrong")

        result = self.login(SEPARATE_ADMIN, "correct")

        self.assertEqual(result, (True, {"account_settings": {}}))
        self.assertTrue(self.session["logged"])
        self.assertTrue(self.session["is_global_admin"])
        self.assertEqual(self.session["username"], SEPARATE_ADMIN)
        self.assertNotIn("admin_is_mail_user", self.session)

    def test_stale_mail_user_flag_is_cleared_for_separate_admin(self):
        self.session["admin_is_mail_user"] = True

        result = self.login(SEPARATE_ADMIN, "correct")

        self.assertTrue(result[0])
        self.assertTrue(self.session["is_global_admin"])
        self.assertNotIn("admin_is_mail_user", self.session)

    def test_verify_password_preserves_existing_session_flags(self):
        self.login(MAIL_USER_ADMIN, "correct")

        result = self.login(MAIL_USER_ADMIN, "correct", verify_password=True)

        self.assertTrue(result[0])
        self.assertTrue(self.session["admin_is_mail_user"])
        self.assertTrue(self.session["is_global_admin"])
        self.assertEqual(self.session["username"], MAIL_USER_ADMIN)

    def test_successful_mail_user_admin_login_sets_session_flag(self):
        result = self.login(MAIL_USER_ADMIN, "correct")

        self.assertTrue(result[0])
        self.assertTrue(self.session["admin_is_mail_user"])
        self.assertTrue(self.session["is_global_admin"])


if __name__ == "__main__":
    unittest.main()
