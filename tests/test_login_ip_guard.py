"""Regression tests for login IP allowlist enforcement.

Covers both login bypasses reported for iRedAdmin:

- Login.POST did not check ADMIN_LOGIN_IP_LIST, so a client outside the
  allowlist could post credentials directly to /login.
- The SQL backend did not check GLOBAL_ADMIN_IP_LIST at all.

The tests load the relevant class/function from the source files so they do
not need a database, LDAP server, or a running web.py application.
"""

import ast
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]

CONTROLLERS = (
    ("sql", ROOT / "controllers/sql/basic.py"),
    ("ldap", ROOT / "controllers/ldap/basic.py"),
)

SQL_AUTH_PATH = ROOT / "libs/sqllib/auth.py"


class ReachedCredentialParsing(Exception):
    """Raised by the fake web.input() once POST gets past the IP check."""


class Redirect(Exception):
    def __init__(self, url):
        super().__init__(url)
        self.url = url


class FakeWeb:
    def __init__(self, ip):
        self.ctx = SimpleNamespace(ip=ip)
        self.config = SimpleNamespace(session_parameters={})
        self.input_called = False

    def input(self, **kwargs):
        self.input_called = True
        raise ReachedCredentialParsing()

    def render(self, template, **kwargs):
        return template, kwargs

    @staticmethod
    def safestr(value):
        return value

    @staticmethod
    def seeother(url):
        raise Redirect(url)


class FakeSession(dict):
    def __init__(self):
        super().__init__(is_global_admin=False, logged=False)
        self.killed = False

    def kill(self):
        self.killed = True
        self.clear()


class Record(dict):
    def __getattr__(self, name):
        return self[name]


class FakeConn:
    def __init__(self, record):
        self.record = record

    def select(self, table, **kwargs):
        if table == "admin":
            return [self.record]
        if table == "domain_admins":
            return [Record(domain="ALL")]
        return []


def load_source_node(path, node_type, name, namespace):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    node = next(
        item for item in tree.body
        if isinstance(item, node_type) and item.name == name
    )

    # compile() requires `type_ignores` on Python 3.8+; older versions ignore
    # the extra attribute.
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(module, str(path), "exec"), namespace)
    return namespace[name]


def load_login(path, web, iredutils):
    return load_source_node(
        path,
        ast.ClassDef,
        "Login",
        {"web": web, "iredutils": iredutils},
    )


def load_sql_auth(session, global_ip_check, password_ok=True):
    web = FakeWeb("10.213.57.30")
    settings = SimpleNamespace(
        default_language="en_US",
        LOCAL_TIMEZONE="GMT",
        SESSION_IGNORE_CHANGE_IP=False,
    )
    iredutils = SimpleNamespace(
        is_email=lambda username: True,
        is_allowed_global_admin_login_ip=global_ip_check,
    )
    iredpwd = SimpleNamespace(
        verify_password_hash=lambda hash_value, password: password_ok,
    )
    sqlutils = SimpleNamespace(
        account_settings_string_to_dict=lambda value: {},
    )
    namespace = {
        "web": web,
        "settings": settings,
        "iredutils": iredutils,
        "iredpwd": iredpwd,
        "TIMEZONES": {},
        "sqlutils": sqlutils,
        "session": session,
    }
    return load_source_node(SQL_AUTH_PATH, ast.FunctionDef, "auth", namespace)


class LoginPostIPGuardTest(unittest.TestCase):
    def test_disallowed_ip_is_rejected_before_password_check(self):
        for backend, path in CONTROLLERS:
            with self.subTest(backend=backend):
                fake_web = FakeWeb("10.213.57.30")
                checked_ips = []

                def is_allowed_admin_login_ip(client_ip, checked_ips=checked_ips):
                    checked_ips.append(client_ip)
                    return False

                iredutils = SimpleNamespace(
                    is_allowed_admin_login_ip=is_allowed_admin_login_ip,
                )
                login = load_login(path, fake_web, iredutils)()

                result = login.POST()

                self.assertEqual(
                    result,
                    ("error_without_login.html", {"error": "NOT_ALLOWED_IP"}),
                )
                self.assertEqual(checked_ips, ["10.213.57.30"])
                self.assertFalse(fake_web.input_called)

    def test_allowed_ip_continues_to_credential_parsing(self):
        for backend, path in CONTROLLERS:
            with self.subTest(backend=backend):
                fake_web = FakeWeb("10.213.57.200")
                iredutils = SimpleNamespace(
                    is_allowed_admin_login_ip=lambda client_ip: True,
                )
                login = load_login(path, fake_web, iredutils)()

                with self.assertRaises(ReachedCredentialParsing):
                    login.POST()


class SqlGlobalAdminIPTest(unittest.TestCase):
    def test_disallowed_ip_is_rejected_before_login(self):
        checked_ips = []
        session = FakeSession()
        auth = load_sql_auth(
            session=session,
            global_ip_check=lambda client_ip: checked_ips.append(client_ip) or False,
        )
        conn = FakeConn(Record(password="{PLAIN}password",
                               language="en_US",
                               settings=""))

        with self.assertRaises(Redirect) as raised:
            auth(conn=conn,
                 username="postmaster@example.com",
                 password="password",
                 account_type="admin")

        self.assertEqual(raised.exception.url, "/login?msg=NOT_ALLOWED_IP")
        self.assertEqual(checked_ips, ["10.213.57.30"])
        self.assertTrue(session.killed)
        self.assertFalse(session.get("logged"))

    def test_allowed_ip_is_able_to_login(self):
        session = FakeSession()
        auth = load_sql_auth(
            session=session,
            global_ip_check=lambda client_ip: True,
        )
        conn = FakeConn(Record(password="{PLAIN}password",
                               language="en_US",
                               settings=""))

        result = auth(conn=conn,
                      username="postmaster@example.com",
                      password="password",
                      account_type="admin")

        self.assertEqual(result, (True, {"account_settings": {}}))
        self.assertTrue(session.get("logged"))

    def test_wrong_password_does_not_check_global_admin_ip(self):
        checked_ips = []
        session = FakeSession()
        auth = load_sql_auth(
            session=session,
            global_ip_check=lambda client_ip: checked_ips.append(client_ip) or True,
            password_ok=False,
        )

        conn = FakeConn(Record(password="{PLAIN}password",
                               language="en_US",
                               settings=""))
        result = auth(conn=conn,
                      username="postmaster@example.com",
                      password="wrong",
                      account_type="admin")

        self.assertEqual(result, (False, "INVALID_CREDENTIALS"))
        self.assertEqual(checked_ips, [])
        self.assertFalse(session.get("logged"))


if __name__ == "__main__":
    unittest.main()
