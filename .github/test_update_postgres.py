import unittest

from update_postgres import update


PINS = """# PostgreSQL PostGIS PLV8 pgvector
11.22  3.2.5  3.2.3  0.5.1
16.9   3.6.4  3.2.3  0.8.7
18.7   3.6.4  3.2.3  0.8.7
"""
DOCKERFILE = "ARG POSTGRES_VERSION=16.9\n"
TABLE = """
<tr><td>PostgreSQL 19 (<a>Preview</a>)</td><td>19.0</td></tr>
<tr><td>PostgreSQL 18 (default)</td><td>18.6</td></tr>
<tr><td>PostgreSQL 17</td><td>17.12</td></tr>
<tr><td>PostgreSQL 16</td>
    <td>16.10</td></tr>
<tr><td>PostgreSQL 11</td><td>11.22</td></tr>
"""


class UpdateTests(unittest.TestCase):
    def test_only_advance_tracked_versions(self):
        result = update(PINS, DOCKERFILE, TABLE)
        self.assertEqual(result, (PINS.replace("16.9", "16.10"), "ARG POSTGRES_VERSION=16.10\n"))
        self.assertEqual(update(*result, TABLE), result)

    def test_non_default_update(self):
        page = TABLE.replace("16.10", "16.9").replace("18.6", "18.8")
        self.assertEqual(update(PINS, DOCKERFILE, page), (PINS.replace("18.7", "18.8"), DOCKERFILE))

    def test_reject_unexpected_input(self):
        for page in ("", TABLE * 2, TABLE.replace("16.10", "17.0"), TABLE.replace("16.10", "16.10beta")):
            with self.subTest(page=page), self.assertRaises(ValueError):
                update(PINS, DOCKERFILE, page)

    def test_reject_stale_default(self):
        with self.assertRaises(ValueError):
            update(PINS, "ARG POSTGRES_VERSION=16.8\n", TABLE)
