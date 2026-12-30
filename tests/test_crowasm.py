import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from crowasm import parse

class CrowAssemblerTests(unittest.TestCase):
    def test_basic_program(self):
        self.assertEqual(parse("PUSHI 65\nOUT\nHALT\n"),
                         bytes([0x10, 65, 0, 0, 0, 0x30, 0x01]))

    def test_label_branch(self):
        result = parse("start: PUSHI 0\nJZ done\nNOP\ndone: HALT\n")
        self.assertEqual(result[5], 0x41)
        self.assertEqual(int.from_bytes(result[6:10], "little"), 11)

    def test_unknown_instruction(self):
        with self.assertRaises(ValueError):
            parse("MAGIC\n")

if __name__ == "__main__":
    unittest.main()
