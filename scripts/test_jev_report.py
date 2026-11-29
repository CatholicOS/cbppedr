import unittest

from jev_report import report

DOC = {"units": {
    "btu:gn.1.1": [{"start": 0, "end": 4, "check": "0123abcd", "choice": "bpers:a", "p": 0.97, "group": "person+place"},
                   {"start": 5, "end": 9, "check": "0123abcd", "choice": None, "p": 0.99, "group": "place-one"}],
    "btu:ex.2.1": [{"start": 0, "end": 4, "check": "0123abcd", "choice": "bpers:a", "p": 0.95, "group": "person+place"}]}}


class JevReportTest(unittest.TestCase):
    def test_by_entry(self):
        out = report(DOC)
        self.assertTrue(out.startswith("bpers:a\t2"))
        self.assertIn("btu:ex.2.1\t0-4\t0.95\tperson+place", out)
        self.assertNotIn("5-9", out)

    def test_by_book_and_none(self):
        self.assertIn("btu:gn.1.1\t0-4\t0.97\tperson+place\tbpers:a", report(DOC, by="book"))
        out = report(DOC, none=True)
        self.assertIn("gn\t1", out)
        self.assertIn("5-9", out)
        self.assertEqual(report(DOC, code="ex").count("\n"), 1)


if __name__ == "__main__":
    unittest.main()
