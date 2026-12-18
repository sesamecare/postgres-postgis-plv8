import unittest

from check_extensions import differences


PINS = """# PostgreSQL PostGIS PLV8 pgvector
11.22  3.2.5  3.2.3  0.5.1
16.15  3.6.4  3.2.3  0.8.7
"""
HTML = """
<table>
<tr><td>Version</td><td><strong>PostGIS extension</strong></td></tr>
<tr><td>PostgreSQL 11</td><td>3.2.5</td></tr>
<tr><td>PostgreSQL 16</td><td>3.6.4</td></tr>
</table>
<table>
<tr><td><a>plv8</a></td><td>Cloud SQL for PostgreSQL uses version 3.2.3, using V8 11.5.</td></tr>
<tr><td>pgvector</td><td>PostgreSQL versions 13 and later support version 0.8.7,
PostgreSQL version 11 supports up to version 0.5.1.</td></tr>
</table>
"""


class ExtensionTests(unittest.TestCase):
    def test_matches_both_version_groups(self):
        self.assertEqual(list(differences(PINS, HTML)), [])

    def test_drift_for_all_extensions(self):
        html = HTML.replace("3.2.5", "3.2.6").replace("3.2.3", "3.2.4").replace("0.8.7", "0.8.8")
        self.assertEqual(list(differences(PINS, html)), [
            "| 11.22 | PostGIS | 3.2.5 | 3.2.6 |",
            "| 11.22 | PLV8 | 3.2.3 | 3.2.4 |",
            "| 16.15 | PLV8 | 3.2.3 | 3.2.4 |",
            "| 16.15 | pgvector | 0.8.7 | 0.8.8 |",
        ])

    def test_incomplete_or_ambiguous_tables_fail(self):
        for html in ("", HTML + HTML, HTML.replace("and later", "only"), HTML.replace("plv8", "js")):
            with self.subTest(html=html), self.assertRaises(ValueError):
                list(differences(PINS, html))
