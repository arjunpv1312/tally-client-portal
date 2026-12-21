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

const compiledCache = new Map();
const mockedModules = new Map();

function compileTsModule(filePath) {
  if (compiledCache.has(filePath)) return compiledCache.get(filePath);
  const source = fs.readFileSync(filePath, "utf8");
  const output = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      jsx: ts.JsxEmit.ReactJSX,
      esModuleInterop: true,
    },
  }).outputText;
  const mod = new Module(filePath, module);
  mod.filename = filePath;
  mod.paths = Module._nodeModulePaths(path.dirname(filePath));
  compiledCache.set(filePath, mod);
  mod._compile(output, filePath);
  return mod;
}

const originalLoad = Module._load;
Module._load = function (request, parent, isMain) {
  if (mockedModules.has(request)) {
    return mockedModules.get(request);
  }
  if (request.startsWith("@/")) {
    const base = path.join(process.cwd(), request.slice(2));
    const target = fs.existsSync(base + ".tsx") ? base + ".tsx" : base + ".ts";
    return compileTsModule(target).exports;
  }
  return originalLoad.call(this, request, parent, isMain);
};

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


class ExportAndProxyTests(unittest.TestCase):
    def test_csv_cell_and_filename_sanitization(self) -> None:
        script = r"""
const assert = require("assert");
mockedModules.set("lucide-react", { Download: () => null, FileText: () => null });
mockedModules.set("sonner", { toast: { error: () => {} } });

const { csvCell, sanitizeExportFilename } = compileTsModule(
  path.join(process.cwd(), "components/ui/ExportButtons.tsx")
).exports;

assert.strictEqual(csvCell("=SUM(A1:A2)"), `"'=SUM(A1:A2)"`);
assert.strictEqual(csvCell("|cmd|' /C calc'!A0"), `"'|cmd|' /C calc'!A0"`);
assert.strictEqual(csvCell("\x00=1+1"), `"'\x00=1+1"`);
assert.strictEqual(csvCell("\tHello"), `"'\tHello"`);
assert.strictEqual(csvCell("\rHello"), `"'\rHello"`);
assert.strictEqual(csvCell('Acme "Co"'), '"Acme ""Co""' + '"');
assert.strictEqual(csvCell("1250"), `"1250"`);

assert.strictEqual(sanitizeExportFilename("tally-sync-vouchers"), "tally-sync-vouchers");
assert.strictEqual(sanitizeExportFilename("../../evil/report.csv"), "evil-report");
assert.strictEqual(sanitizeExportFilename("..."), "tally-sync-export");
console.log("csv-ok");
"""
        result = run_node_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("csv-ok", result.stdout)

    def test_proxy_redirects_html_and_returns_503_json_on_auth_outage(self) -> None:
        script = r"""
const assert = require("assert");
process.env.NEXT_PUBLIC_SUPABASE_URL = "https://proj.supabase.co";
process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY = "anon-key";

mockedModules.set("@supabase/ssr", {
  createServerClient: () => ({
    auth: {
      getUser: async () => {
        throw new Error("Supabase outage");
      },
    },
  }),
});

mockedModules.set("next/server", {
  NextResponse: {
    next: () => ({ cookies: { getAll: () => [] } }),
    redirect: (dest) => ({
      kind: "redirect",
      status: 307,
      location: String(dest),
      cookies: { set: () => {} },
    }),
    json: (body, init) => ({
      kind: "json",
      status: init?.status ?? 200,
      body,
    }),
  },
});

const { proxy } = compileTsModule(path.join(process.cwd(), "proxy.ts")).exports;

function makeRequest(acceptHeader) {
  const nextUrl = new URL("https://portal.example/dashboard");
  nextUrl.clone = () => new URL(nextUrl.toString());
  return {
    nextUrl,
    headers: new Headers(acceptHeader ? { accept: acceptHeader } : {}),
    cookies: { getAll: () => [], set: () => {} },
  };
}

const htmlRes = await proxy(makeRequest("text/html,application/xhtml+xml"));
assert.strictEqual(htmlRes.kind, "redirect");
assert.strictEqual(htmlRes.location, "https://portal.example/login?error=auth_unavailable");

const jsonRes = await proxy(makeRequest("application/json"));
assert.strictEqual(jsonRes.kind, "json");
assert.strictEqual(jsonRes.status, 503);
console.log("proxy-ok");
"""
        result = run_node_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("proxy-ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
