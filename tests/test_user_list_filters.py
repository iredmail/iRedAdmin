"""Regression tests for filter parameters in user list navigation links."""

import unittest
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates" / "default"
USERLIST_PATH = "/iredadmin/users/example.com"
CUSTOM_FILTERS = (
    "file_size_format",
    "cut_string",
    "convert_to_percentage",
    "epoch_seconds_to_gmt",
    "epoch_days_to_date",
    "set_datetime_format",
    "generate_random_password",
    "utc_to_timezone",
)


def identity_filter(value, *args, **kwargs):
    return value


class PagerUsers(list):
    """Reach pager rendering without coupling these tests to user row markup."""

    def __bool__(self):
        return True

    def __len__(self):
        return 1


class LinkCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href)


def render_links(
    backend,
    *,
    first_char="A",
    order_name="name",
    order_by_desc=False,
    disabled_only=False,
):
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        extensions=["jinja2.ext.do"],
    )
    env.globals.update(
        _=lambda text: text,
        ctx=SimpleNamespace(homepath="/iredadmin"),
        session={"username": "admin@example.com"},
        skin="default",
        csrf_token=lambda: "csrf-token",
        page_size_limit=2,
    )
    env.filters.update({name: identity_filter for name in CUSTOM_FILTERS})
    template = env.get_template(f"{backend}/user/list.html")
    html = template.render(
        ctx=SimpleNamespace(homepath="/iredadmin"),
        session={"username": "admin@example.com"},
        skin="default",
        users=PagerUsers(),
        cur_domain="example.com",
        cur_page=1,
        total=4,
        used_quotas={},
        order_name=order_name,
        order_by_desc=order_by_desc,
        all_first_chars=["A"],
        first_char=first_char,
        disabled_only=disabled_only,
        days_to_keep_removed_mailbox=[],
        msg=None,
        all_are_admins=False,
    )
    collector = LinkCollector()
    collector.feed(html)
    return collector.hrefs


def query_for(hrefs, path, order_name=None):
    matches = []
    for href in hrefs:
        parsed = urlsplit(href)
        query = parse_qs(parsed.query, keep_blank_values=True)
        if parsed.path != path:
            continue
        if order_name is not None and query.get("order_name") != [order_name]:
            continue
        matches.append(query)

    if not matches:
        raise AssertionError(f"No link for {path=} and {order_name=}: {hrefs}")
    if any(query != matches[0] for query in matches[1:]):
        raise AssertionError(f"Inconsistent queries for {path=} and {order_name=}: {matches}")
    return matches[0]


class UserListFilterTest(unittest.TestCase):
    def test_pagination_preserves_filter_order_and_direction(self):
        for backend in ("sql", "ldap"):
            with self.subTest(backend=backend):
                links = render_links(backend, order_by_desc=True)
                self.assertEqual(
                    query_for(links, f"{USERLIST_PATH}/page/2"),
                    {
                        "starts_with": ["A"],
                        "order_name": ["name"],
                        "order_by": ["desc"],
                    },
                )

    def test_pagination_supports_filter_without_sorting(self):
        for backend in ("sql", "ldap"):
            with self.subTest(backend=backend):
                links = render_links(backend, order_name="invalid")
                self.assertEqual(
                    query_for(links, f"{USERLIST_PATH}/page/2"),
                    {"starts_with": ["A"]},
                )

    def test_pagination_omits_empty_filter(self):
        for backend in ("sql", "ldap"):
            with self.subTest(backend=backend):
                links = render_links(
                    backend,
                    first_char=None,
                    order_name="quota",
                    order_by_desc=True,
                )
                self.assertEqual(
                    query_for(links, f"{USERLIST_PATH}/page/2"),
                    {"order_name": ["quota"], "order_by": ["desc"]},
                )

    def test_disabled_pagination_preserves_filter(self):
        for backend in ("sql", "ldap"):
            with self.subTest(backend=backend):
                links = render_links(backend, disabled_only=True)
                self.assertEqual(
                    query_for(links, f"{USERLIST_PATH}/disabled/page/2"),
                    {"starts_with": ["A"], "order_name": ["name"]},
                )

    def test_sort_headers_preserve_filter(self):
        for backend in ("sql", "ldap"):
            with self.subTest(backend=backend):
                links = render_links(backend)
                self.assertEqual(
                    query_for(links, USERLIST_PATH, order_name="name"),
                    {
                        "order_name": ["name"],
                        "order_by": ["desc"],
                        "starts_with": ["A"],
                    },
                )
                self.assertEqual(
                    query_for(links, USERLIST_PATH, order_name="quota"),
                    {
                        "order_name": ["quota"],
                        "order_by": ["desc"],
                        "starts_with": ["A"],
                    },
                )

    def test_sort_headers_omit_empty_filter(self):
        for backend in ("sql", "ldap"):
            with self.subTest(backend=backend):
                links = render_links(backend, first_char=None)
                self.assertEqual(
                    query_for(links, USERLIST_PATH, order_name="name"),
                    {"order_name": ["name"], "order_by": ["desc"]},
                )
                self.assertEqual(
                    query_for(links, USERLIST_PATH, order_name="quota"),
                    {"order_name": ["quota"], "order_by": ["desc"]},
                )


if __name__ == "__main__":
    unittest.main()
