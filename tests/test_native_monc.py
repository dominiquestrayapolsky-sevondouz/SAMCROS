import pathlib, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
KERNEL=(ROOT/"kernel/src/kernel.c").read_text()
class NativeMonCTests(unittest.TestCase):
    def test_native_command_exists(self):
        self.assertIn('str_eq(line, "monc help")', KERNEL)
        self.assertIn('starts_with(line, "monc check ")', KERNEL)
    def test_fail_closed_anchor(self):
        self.assertIn('unsupported or ambiguous Anchor syntax', KERNEL)
    def test_validation_is_not_authorization(self):
        self.assertIn('not capability authorization', KERNEL)
if __name__=="__main__": unittest.main()
