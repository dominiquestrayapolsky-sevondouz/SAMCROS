import importlib.util, pathlib, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("monc", ROOT/"tools/monc.py")
monc=importlib.util.module_from_spec(spec); spec.loader.exec_module(monc)

class MonCTests(unittest.TestCase):
    def test_validate(self):
        ast=monc.parse((ROOT/"examples/hello.monc").read_text())
        self.assertEqual(ast["Anchor"], ">1")
    def test_reject_never_executes(self):
        src='Point("x")\nAnchor("<0")\nCaps("x", target="console", capability="console.write")'
        self.assertEqual(monc.evaluate(monc.parse(src))["status"], "rejected")
    def test_reflect_holds(self):
        src='Point("x")\nAnchor("=5")\nCaps("x", target="console", capability="console.write")'
        self.assertEqual(monc.evaluate(monc.parse(src))["status"], "held")
    def test_unknown_syntax_fails_closed(self):
        with self.assertRaises(monc.MonCError): monc.parse('RUN rm -rf /')
if __name__=="__main__": unittest.main()
