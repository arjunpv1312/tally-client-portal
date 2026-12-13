import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class FormatAndCleanupTests(unittest.TestCase):
    def test_format_helpers_handle_numbers_strings_and_non_finite(self) -> None:
        script = r"""
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const Module = require("module");
const ts = require(path.join(process.cwd(), "node_modules/typescript"));

const sourcePath = path.join(process.cwd(), "lib/format.ts");
const output = ts.transpileModule(fs.readFileSync(sourcePath, "utf8"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const mod = new Module(sourcePath, module);
mod._compile(output, sourcePath);

const { toFiniteNumber, formatInrCurrency, formatInrNumber } = mod.exports;

assert.strictEqual(toFiniteNumber("1234.5"), 1234.5);
assert.strictEqual(toFiniteNumber(null), 0);
assert.strictEqual(toFiniteNumber(undefined), 0);
assert.strictEqual(toFiniteNumber("bad"), 0);
assert.strictEqual(toFiniteNumber(Infinity), 0);

assert.strictEqual(formatInrNumber(100000), "1,00,000");
assert.strictEqual(formatInrNumber("bad"), "0");
assert.ok(formatInrCurrency(100000).includes("1,00,000"));
assert.ok(formatInrCurrency("NaN").includes("0"));
console.log("format-ok");
"""
        completed = subprocess.run(
            ["node", "-e", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("format-ok", completed.stdout)

    def test_dead_code_removed_and_sliding_panel_reused(self) -> None:
        self.assertFalse(
            (ROOT / "components" / "dashboard" / "SyncStatusPill.tsx").exists()
        )
        charts = (ROOT / "components" / "FinancialCharts.tsx").read_text(encoding="utf-8")
        self.assertNotIn("SalesExpensesBarChart", charts)

        skeletons = (ROOT / "components" / "LoadingSkeleton.tsx").read_text(encoding="utf-8")
        self.assertNotIn("GlassSkeleton", skeletons)

        badge = (ROOT / "components" / "ui" / "IntegrityBadge.tsx").read_text(encoding="utf-8")
        self.assertIn("SlidingPanel", badge)

        pylint_yml = (ROOT / ".github" / "workflows" / "pylint.yml").read_text(encoding="utf-8")
        self.assertIn("actions/setup-python@v5", pylint_yml)
        self.assertNotIn('"3.8"', pylint_yml)
        self.assertNotIn('"3.9"', pylint_yml)


if __name__ == "__main__":
    unittest.main()
