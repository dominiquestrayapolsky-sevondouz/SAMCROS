import pathlib, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
K=(ROOT/"kernel/src/kernel.c").read_text()
DOC=(ROOT/"docs/MONC_LANGUAGE_REFERENCE.md").read_text()
class MonCCatalogueTests(unittest.TestCase):
    def test_all_26_roots_in_kernel(self):
        for name in ["Anchor","Beer","Caps","Don","Evals","Floor","Grow","Honcho",
                     "Inca","Joint","Ket","Lap","Mark","Nap","Oh","Point","Queue",
                     "Rinse","Sort","To","Usb","Von","Word","Xpt","York","Zap"]:
            self.assertIn('"'+name+'"', K)
    def test_native_discovery_commands(self):
        for command in ["monc list","monc roots","monc info ","monc demo","monc check "]:
            self.assertIn(command, K)
    def test_unresolved_semantics_documented(self):
        for symbol in ["`:`","`[[...]]`","`((...))`","Honcho"]:
            self.assertIn(symbol, DOC)
if __name__=="__main__": unittest.main()
