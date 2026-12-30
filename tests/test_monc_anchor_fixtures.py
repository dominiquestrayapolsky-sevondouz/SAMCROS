import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location(
    "monc_reference", ROOT / "tools" / "monc.py"
)
monc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monc)


class MonCAnchorFixtureTests(unittest.TestCase):
    def test_v1_anchor_fixture(self):
        fixture = ROOT / "tests" / "fixtures" / "monc_anchor_v1.tsv"

        for line in fixture.read_text(encoding="utf-8").splitlines():
            expression, expected = line.split("\t")

            source = (
                'Point("fixture")\n'
                f'Anchor("{expression}")\n'
                'Caps("inspect", target="fixture", capability="fixture.read")'
            )

            result = monc.evaluate(monc.parse(source))
            self.assertEqual(result["status"], expected)


if __name__ == "__main__":
    unittest.main()
