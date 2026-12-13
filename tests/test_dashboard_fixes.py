import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def run_node_test(test_body: str) -> subprocess.CompletedProcess[str]:
    harness = r"""
const fs = require("fs");
const path = require("path");
const Module = require("module");
const ts = require(path.join(process.cwd(), "node_modules/typescript"));

function compileTsModule(filePath) {
  const source = fs.readFileSync(filePath, "utf8");
  const output = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
    },
  }).outputText;
  const mod = new Module(filePath, module);
  mod.filename = filePath;
  mod.paths = Module._nodeModulePaths(path.dirname(filePath));
  mod._compile(output, filePath);
  return mod;
}

(async () => {
""" + test_body + r"""
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    return subprocess.run(
        ["node", "-e", harness],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


class DashboardFixesTests(unittest.TestCase):
    def test_local_vault_isolates_gst_vouchers_and_preserves_existing_fields(self) -> None:
        script = r"""
const assert = require("assert");
const {
  clearLocalVault,
  mergeLocalVault,
  readLocalVault,
} = compileTsModule(path.join(process.cwd(), "lib/cache/localVault.ts")).exports;

await clearLocalVault("comp-1");
await mergeLocalVault("comp-1", "vouchers", [
  { id: "v1", voucher_number: "S-001", party_name: "Acme", total_amount: 118 },
]);
await mergeLocalVault("comp-1", "gst_vouchers", [
  { id: "v1", voucher_date: "2026-10-15", cgst_amount: 9 },
]);
await mergeLocalVault("comp-1", "vouchers", [
  { id: "v1", cgst_amount: 9 },
]);

const snap = await readLocalVault("comp-1");
assert.strictEqual(snap.vouchers.length, 1);
assert.strictEqual(snap.vouchers[0].voucher_number, "S-001");
assert.strictEqual(snap.vouchers[0].party_name, "Acme");
assert.strictEqual(snap.vouchers[0].cgst_amount, 9);
assert.strictEqual(snap.gst_vouchers.length, 1);
assert.strictEqual(snap.gst_vouchers[0].voucher_number, undefined);
console.log("vault-ok");
"""
        result = run_node_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("vault-ok", result.stdout)

    def test_dashboard_and_gst_contracts_are_fixed(self) -> None:
        dashboard = (ROOT / "app" / "dashboard" / "page.tsx").read_text(encoding="utf-8")
        gst_page = (ROOT / "app" / "dashboard" / "gst" / "page.tsx").read_text(encoding="utf-8")

        self.assertIn("cgst_amount, sgst_amount, igst_amount", dashboard)
        self.assertIn('.order("voucher_date", { ascending: false })', dashboard)
        self.assertNotIn("voucherVariants", dashboard)
        self.assertIn("voucherTruncated", dashboard)

        self.assertIn('"gst_vouchers"', gst_page)
        self.assertIn("setReloadVersion", gst_page)
        self.assertIn("[dateRange.endDate, dateRange.startDate, reloadVersion]", gst_page)
        self.assertNotIn('realtimeStatus="SUBSCRIBED"', gst_page)
        self.assertIn("truncationWarning", gst_page)

    def test_period_formatters_guard_invalid_values(self) -> None:
        script = r"""
const assert = require("assert");
const dashboardSrc = fs.readFileSync(path.join(process.cwd(), "app/dashboard/page.tsx"), "utf8");
const gstSrc = fs.readFileSync(path.join(process.cwd(), "app/dashboard/gst/page.tsx"), "utf8");

const extractFn = (src, name) => {
  const start = src.indexOf(`function ${name}(`);
  assert.ok(start !== -1, `Missing ${name}`);
  let depth = 0;
  let started = false;
  for (let i = start; i < src.length; i += 1) {
    if (src[i] === "{") { depth += 1; started = true; }
    if (src[i] === "}") { depth -= 1; if (started && depth === 0) return src.slice(start, i + 1); }
  }
  throw new Error(`Unterminated ${name}`);
};

const formatPeriodJs = ts.transpileModule(extractFn(dashboardSrc, "formatPeriod"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const formatMonthJs = ts.transpileModule(extractFn(gstSrc, "formatMonth"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;

const fnPeriod = new Function(formatPeriodJs + "; return formatPeriod;")();
const fnMonth = new Function(formatMonthJs + "; return formatMonth;")();

for (const fn of [fnPeriod, fnMonth]) {
  assert.strictEqual(fn("unknown"), "unknown");
  assert.strictEqual(fn(""), "Unknown");
  assert.strictEqual(fn("2026-13"), "2026-13");
  assert.ok(fn("2026-10").includes("2026"));
  assert.ok(fn("2026-10-01").includes("2026"));
}
console.log("formatters-ok");
"""
        result = run_node_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("formatters-ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
