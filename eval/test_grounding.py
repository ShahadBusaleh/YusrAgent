"""Groundedness check: invented facts are refused, real answers still pass."""
import json
import unittest
from pathlib import Path

from app.security.governance import validate_output

ROOT = Path(__file__).resolve().parent
SOURCES = [{
    "id": "LAW037",
    "text": "Article: 109\nRule: A worker is entitled to paid annual leave of at least 21 days, "
            "raised to 30 days after five consecutive years with the same employer.",
}]


class GroundingCases(unittest.TestCase):
    def test_real_answer_passes(self):
        self.assertTrue(validate_output(
            "A worker is entitled to at least 21 days of paid annual leave, raised to 30 days "
            "after 5 consecutive years [Source: LAW037].", SOURCES))

    def test_invented_number_is_refused_even_with_a_real_citation(self):
        self.assertFalse(validate_output(
            "Every worker is entitled to 45 days of paid annual leave per year [Source: LAW037].", SOURCES))

    def test_unrelated_text_is_refused_even_with_a_real_citation(self):
        self.assertFalse(validate_output(
            "Remote contractors receive housing vouchers whenever management authorises overseas "
            "relocation [Source: LAW037].", SOURCES))

    def test_number_repeated_from_the_question_is_allowed(self):
        answer = "No, not 45 days: a worker is entitled to at least 21 days of annual leave [Source: LAW037]."
        self.assertFalse(validate_output(answer, SOURCES))
        self.assertTrue(validate_output(answer, SOURCES, "Am I entitled to 45 days?"))

    def test_ids_and_list_markers_are_not_facts(self):
        self.assertTrue(validate_output(
            "7. A worker is entitled to paid annual leave of 21 days (LAW037, AAM-POL-013).", SOURCES))

    def test_honest_no_answer_passes(self):
        self.assertTrue(validate_output(
            "The retrieved documents do not contain information about parental benefits for a worker.", SOURCES))

    def test_every_saved_consultant_answer_still_passes(self):
        lines = (ROOT / "golden" / "consultant_rag_results.jsonl").read_text(encoding="utf-8").splitlines()
        rows = [r for r in map(json.loads, filter(str.strip, lines)) if r["success"]]
        self.assertGreater(len(rows), 20)
        for row in rows:
            with self.subTest(row["id"]):
                self.assertTrue(validate_output(
                    row["answer"], [{"text": text} for text in row["contexts"]], row["question"]))


if __name__ == "__main__":
    unittest.main()
