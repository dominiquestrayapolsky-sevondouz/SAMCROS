import importlib.util
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_python_monc():
    spec = importlib.util.spec_from_file_location("monc_reference", ROOT / "tools" / "monc.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class P2InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.monc = load_python_monc()
        cls.fixtures = ROOT / "tests/fixtures/monc_p2"

    def test_anchor_contract(self):
        for line in (self.fixtures / "anchor_status.tsv").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            expression, expected = line.split("\t")
            source = (
                'Point("P2 probe")\n'
                f'Anchor("{expression}")\n'
                'Caps("mem.info", target="*", capability="mem.read")\n'
            )
            result = self.monc.evaluate(self.monc.parse(source))
            self.assertEqual(result["status"], expected.strip())
            self.assertNotEqual(result.get("authorized"), True)

    def test_full_plan_statuses(self):
        expected = {
            "granted_mem.monc": "validated",
            "granted_heap.monc": "validated",
            "denied_cap.monc": "validated",
            "held.monc": "held",
            "rejected.monc": "rejected",
        }
        for name, status in expected.items():
            source = (self.fixtures / "programs" / name).read_text(encoding="utf-8")
            result = self.monc.evaluate(self.monc.parse(source))
            self.assertEqual(result["status"], status, name)
            self.assertNotEqual(result.get("authorized"), True, name)

        unsupported = (self.fixtures / "programs" / "unsupported.monc").read_text(encoding="utf-8")
        with self.assertRaises(self.monc.MonCError):
            self.monc.evaluate(self.monc.parse(unsupported))

    def test_c_abi_harness(self):
        harness = ROOT / "crates/monc-core/target/p2_monc_interop"
        if not harness.is_file():
            self.skipTest(f"C ABI harness not built: {harness}; run `make p2-interfaces`")
        result = subprocess.run([str(harness)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS: P2 C ABI anchor conformance", result.stdout)

    def test_host_interop_script(self):
        result = subprocess.run(
            [
                "python3", str(ROOT / "scripts/monc_interop.py"),
                "--c-harness", str(ROOT / "crates/monc-core/target/p2_monc_interop"),
            ],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0 and not (ROOT / "crates/monc-core/target/p2_monc_interop").is_file():
            self.skipTest("C ABI harness not built; run `make p2-interfaces`")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"schema": "samcros-p2-monc-interop/1"', result.stdout)


if __name__ == "__main__":
    unittest.main()