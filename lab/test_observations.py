"""Distinguish release checks, developer tests and transport retries in offline exports."""
import unittest
from unittest.mock import patch

from . import director, report


class Observations(unittest.TestCase):
    def test_reads_and_test_outcomes_at_handoff(self):
        events = [dict(event="start", time=6), dict(event="context", name="files"),
                  dict(event="context", name="read"), dict(event="context", name="read"),
                  dict(event="edit", time=71), dict(event="context", name="read"),
                  dict(event="tested", count=4, code=1), dict(event="tested", count=5, code=0)]
        row = report.event_metrics(events)
        self.assertEqual((row["first_edit"],row["early_reads"]), ("1:05",2))
        self.assertEqual((row["first_unit"],row["unit"]), ("4 · fail","5 · pass"))
        self.assertNotIn("first_edit",report.event_metrics(events[:3]))

    def test_count_retries_do_not_inflate_confirmed_usage(self):
        retries = [dict(kind="count", delay=s, uncertain=False) for s in (5, 10, 15)]
        retry = report.retry_summary(retries)
        self.assertEqual(retry, dict(retries=3, count_retries=3, retry_seconds=30, uncertain=0))
        rows = {(0, "A"): dict(retry, images=0, requests=1),
                (0, "B"): dict(report.retry_summary([]), images=0, requests=2)}
        with patch.object(report, "api_usage", return_value=(rows, [])):
            cards = list(director.usage_cards(None))
        self.assertIn(["Scheduled wait · seconds", "30", "0"], cards[0][3])
        self.assertIn(["Responses", "1", "2"], cards[1][3])
        self.assertIn(["Generated images", "0", "0"], cards[2][3])

    def test_missing_retry_data_is_not_zero(self):
        self.assertEqual(report.retry_summary([{"kind": "text"}]), {})
        retry = report.retry_summary([dict(kind="text", delay=5, uncertain=True)])
        self.assertEqual((retry["uncertain"], retry["count_retries"]), (1, 0))

    def test_no_tests_is_distinct_from_missing_data_and_failed_tests(self):
        data = {(1, a): dict(tests=0, final="31 / 31", browser="19 / 19") for a in "AB"}
        card = director.probe_card(data, 1)
        self.assertIn(["Developer test functions", "0", "0"], card[3])
        self.assertIn(["Independent API checks", "31 / 31", "31 / 31"], card[3])
        self.assertIsNone(director.probe_card(data, 4))
        data[1, "B"].update(tests=1, **{report.PROBES[1]: "0 / 1"})
        self.assertIn([report.PROBES[1], "—", "0 / 1"], director.probe_card(data, 1)[3])
