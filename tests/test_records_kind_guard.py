"""Guard for the lesson learnt in #39.

Every SQL statement on the `records` table that filters rows must filter by `kind`
with a bound parameter, and REPORT_KIND may only be defined in app/storage.py.
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORAGE = ROOT / "app" / "storage.py"
SCAN_DIRS = (ROOT / "app", ROOT / "scripts")

RECORDS_SQL = re.compile(r"\b(?:FROM|INTO|UPDATE)\s+records\b", re.IGNORECASE)
INSERT_SQL = re.compile(r"^\s*(?:INSERT|REPLACE)\b", re.IGNORECASE)
INSERT_KIND = re.compile(r"\bINSERT\s+(?:OR\s+\w+\s+)?INTO\s+records\s*\([^)]*\bkind\b", re.IGNORECASE)
WHERE_CLAUSE = re.compile(r"\bWHERE\b", re.IGNORECASE)
KIND_FILTER = re.compile(r"\bkind\s*=\s*\?", re.IGNORECASE)


def sql_violations(sql: str) -> list[str]:
    """Reasons `sql` breaks the records/kind rule; empty list when it is fine."""
    text = " ".join(sql.split())
    if not RECORDS_SQL.search(text):
        return []
    if INSERT_SQL.search(text):
        return [] if INSERT_KIND.search(text) else [f"INSERT into records must write the kind column: {text}"]
    if not WHERE_CLAUSE.search(text):
        # Unfiltered listings such as list_records() expose `kind` on every row.
        return []
    if KIND_FILTER.search(text):
        return []
    return [f"records query filters rows without a kind = ? predicate: {text}"]


def source_violations(source: str, *, is_storage: bool) -> list[str]:
    """Violations found in one module's source text."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.extend(sql_violations(node.value))
        if is_storage or not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if not any(isinstance(target, ast.Name) and target.id == "REPORT_KIND" for target in targets):
            continue
        value = node.value
        alias = (
            isinstance(value, ast.Attribute)
            and value.attr == "REPORT_KIND"
            and isinstance(value.value, ast.Name)
            and value.value.id == "storage"
        )
        if not alias:
            found.append("REPORT_KIND must only be defined in app/storage.py (alias storage.REPORT_KIND)")
    return found


def repo_violations() -> list[str]:
    problems: list[str] = []
    for directory in SCAN_DIRS:
        for path in sorted(directory.rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            for problem in source_violations(text, is_storage=path == STORAGE):
                problems.append(f"{path.relative_to(ROOT)}: {problem}")
    return problems


class RecordsSqlRuleTest(unittest.TestCase):
    def test_flags_the_query_that_caused_issue_39(self):
        bad = (
            "SELECT COUNT(*) FROM records WHERE same_incident_id IS NULL OR TRIM(same_incident_id) = ''"
        )
        self.assertEqual(len(sql_violations(bad)), 1, bad)

    def test_accepts_the_fixed_query(self):
        good = (
            "SELECT COUNT(*) FROM records WHERE kind = ? AND"
            " (same_incident_id IS NULL OR TRIM(same_incident_id) = '')"
        )
        self.assertEqual(sql_violations(good), [])

    def test_flags_update_and_delete_without_kind(self):
        for bad in (
            "UPDATE records SET payload = ? WHERE id = ?",
            "DELETE FROM records WHERE report_id = ?",
            "SELECT MAX(verified_at) FROM records WHERE source_url = ?",
        ):
            with self.subTest(sql=bad):
                self.assertTrue(sql_violations(bad), bad)

    def test_flags_insert_that_does_not_write_kind(self):
        self.assertTrue(sql_violations("INSERT INTO records (payload, source_url) VALUES (?, ?)"))
        self.assertEqual(
            sql_violations("INSERT INTO records (kind, payload, source_url) VALUES (?, ?, ?)"), []
        )

    def test_unfiltered_listing_is_allowed(self):
        self.assertEqual(sql_violations("SELECT * FROM records ORDER BY id"), [])

    def test_other_tables_are_not_checked(self):
        self.assertEqual(sql_violations("SELECT id FROM source_checks WHERE url = ?"), [])


class ReportKindRuleTest(unittest.TestCase):
    def test_flags_redefinition_outside_storage(self):
        source = 'REPORT_KIND = "nhtsa_sgo_report"\n'
        self.assertEqual(len(source_violations(source, is_storage=False)), 1)

    def test_flags_annotated_redefinition_outside_storage(self):
        source = 'REPORT_KIND: str = "nhtsa_sgo_report"\n'
        self.assertEqual(len(source_violations(source, is_storage=False)), 1)

    def test_allows_alias_of_storage_constant(self):
        source = "REPORT_KIND = storage.REPORT_KIND\n"
        self.assertEqual(source_violations(source, is_storage=False), [])

    def test_allows_definition_in_storage(self):
        source = 'REPORT_KIND = "nhtsa_sgo_report"\n'
        self.assertEqual(source_violations(source, is_storage=True), [])


class RepoConformanceTest(unittest.TestCase):
    def test_repo_satisfies_the_records_kind_rule(self):
        self.assertEqual(repo_violations(), [])

    def test_storage_folder_is_scanned(self):
        self.assertIn(ROOT / "app" / "storage.py", [path for directory in SCAN_DIRS for path in directory.rglob("*.py")])


if __name__ == "__main__":
    unittest.main()
