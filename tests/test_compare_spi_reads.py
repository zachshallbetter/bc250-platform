from pathlib import Path
import tempfile
import unittest

from tools.compare_spi_reads import compare, compare_read_addresses, read_events


def reads(*ranges):
    return ({"offset": start, "length": length} for start, length in ranges)


class ReadAddressComparisonTests(unittest.TestCase):
    def test_adjacent_reads_can_be_grouped_differently(self):
        board = ((0, 4), (4, 4), (16, 4))
        emulator = ((0, 8), (16, 4))
        self.assertEqual(compare(reads(*board), reads(*emulator))["status"], "mismatch")
        self.assertEqual(compare_read_addresses(reads(*board), reads(*emulator)),
                         {"status": "match", "matched_bytes": 12})

    def test_shorter_trace_can_end_inside_a_packet(self):
        self.assertEqual(compare_read_addresses(reads((8, 8)), reads((8, 4))),
                         {"status": "matched_prefix", "matched_bytes": 4})
        self.assertEqual(compare_read_addresses(reads((8, 4)), reads((8, 8))),
                         {"status": "reference_exhausted", "matched_bytes": 4})

    def test_a_repeated_read_is_significant(self):
        result = compare_read_addresses(reads((0, 4), (0, 4), (4, 4)), reads((0, 8)))
        self.assertEqual(result, {"status": "mismatch", "matched_bytes": 4,
                                  "reference_read": 2, "candidate_read": 1,
                                  "expected_offset": 0, "observed_offset": 4})

    def test_a_gap_is_reported_at_the_first_differing_offset(self):
        result = compare_read_addresses(reads((0, 8)), reads((0, 4), (8, 4)))
        self.assertEqual(result, {"status": "mismatch", "matched_bytes": 4,
                                  "reference_read": 1, "candidate_read": 2,
                                  "expected_offset": 4, "observed_offset": 8})

    def test_missing_traces(self):
        self.assertEqual(compare_read_addresses(reads((0, 4)), reads()),
                         {"status": "no_reads", "matched_bytes": 0})
        with self.assertRaisesRegex(ValueError, "reference has no reads"):
            compare_read_addresses(reads(), reads((0, 4)))

class ReadEventTests(unittest.TestCase):
    def test_blank_lines_carry_no_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reads.jsonl"
            path.write_text('{"offset": 0, "length": 4}\n\n{"offset": 4, "length": 4}\n\n')
            self.assertEqual(list(read_events(path)), [{"offset": 0, "length": 4}, {"offset": 4, "length": 4}])
