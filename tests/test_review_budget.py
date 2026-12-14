"""Review continuation budget contracts; local and synthetic, no platform calls."""
import unittest

from unincognito.server import review_request_budget


class ReviewRequestBudgetTests(unittest.TestCase):
    def test_new_run_and_legacy_review_default_to_one_hundred(self):
        self.assertEqual(review_request_budget(None, []), 200)
        self.assertEqual(review_request_budget({'requests': 5, 'elapsed_seconds': 2}, ['https://example.org/profile']), 100)
        self.assertEqual(review_request_budget({'limits': {}, 'requests': 5}, []), 100)

    def test_review_retains_original_allowance_including_greater_than_default(self):
        previous = {'limits': {'requests': 200}, 'requests': 108, 'elapsed_seconds': 96.2}
        self.assertEqual(review_request_budget(previous, ['https://example.org/profile']), 200)
        self.assertEqual(review_request_budget({'limits': {'requests': 10000}, 'requests': 0}, []), 10000)

    def test_invalid_saved_limit_is_rejected_not_silently_increased(self):
        for invalid in (True, False, 0, -1, 10001, 1.5, '200', None):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    review_request_budget({'limits': {'requests': invalid}, 'requests': 0}, ['https://example.org/profile'])

    def test_exhausted_request_or_time_budget_cannot_consume_approval(self):
        for requests, elapsed in ((200, 20), (201, 20), (10, 240), (10, 241)):
            with self.subTest(requests=requests, elapsed=elapsed):
                previous = {'limits': {'requests': 200}, 'requests': requests, 'elapsed_seconds': elapsed}
                with self.assertRaises(ValueError):
                    review_request_budget(previous, ['https://example.org/profile'])
                self.assertEqual(review_request_budget(previous, []), 200)

    def test_immediately_below_limits_is_accepted(self):
        previous = {'limits': {'requests': 200}, 'requests': 199, 'elapsed_seconds': 239.9}
        self.assertEqual(review_request_budget(previous, ['https://example.org/profile']), 200)
