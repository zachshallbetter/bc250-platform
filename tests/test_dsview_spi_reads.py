import unittest
from collections import Counter

from tools.dsview_spi_reads import standard_reads


def frame(*data, extra_bits=0):
    """MOSI bits for one chip-select frame: the given bytes MSB first, plus trailing partial bits."""
    return [byte >> shift & 1 for byte in data for shift in range(7, -1, -1)] + [0] * extra_bits


class StandardReadTests(unittest.TestCase):
    def export(self, *frames):
        dropped = Counter()
        return list(standard_reads(frames, dropped)), dropped

    def test_complete_standard_reads_are_exported(self):
        reads, dropped = self.export(frame(0x03, 0x00, 0x00, 0x10, 0, 0, 0, 0), frame(0x03, 0xFF, 0xFF, 0xFC, 0, 0, 0, 0))
        self.assertEqual(reads, [{"offset": 16, "length": 4}, {"offset": 0xFFFFFC, "length": 4}])
        self.assertEqual(dropped, Counter())

    def test_non_read_commands_are_ignored_without_counting(self):
        reads, dropped = self.export(frame(0x05, 0x00), frame(0x9F, 0, 0, 0), frame(0x06))
        self.assertEqual((reads, dropped), ([], Counter()))

    def test_unexportable_read_frames_are_counted(self):
        reads, dropped = self.export(
            frame(0x03, 0xFF, 0xFF, 0xFE, 0, 0, 0, 0),         # crosses the 16 MiB end
            frame(0x03, 0x00, 0x00),                            # no whole address and data
            frame(0x03, 0x00, 0x00, 0x10, 0, extra_bits=3),     # partial data byte
            frame(0x0B, 0x00, 0x00, 0x10, 0, 0, 0),             # fast read
            frame(0xEB, 0x00, 0x00, 0x10, 0, 0),                # quad I/O read
            frame(0x03, 0x00, 0x00, 0x20, 0, 0))
        self.assertEqual(reads, [{"offset": 32, "length": 2}])
        self.assertEqual(dropped, Counter({"standard_read_past_16mib": 1, "partial_standard_read": 2,
                                           "fast_read": 1, "quad_io_read": 1}))


if __name__ == "__main__":
    unittest.main()
