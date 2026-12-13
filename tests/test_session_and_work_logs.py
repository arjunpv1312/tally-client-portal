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


class SessionAndWorkLogTests(unittest.TestCase):
    def test_clear_stored_auth_tokens_clears_storages_and_cookies(self) -> None:
        script = r"""
const assert = require("assert");
mockedModules.set("react", { useEffect: () => {}, useRef: () => ({}), useState: () => [false, () => {}] });
mockedModules.set("sonner", { toast: { error: () => {} } });
mockedModules.set("@/lib/supabase", { getBrowserSupabase: () => ({}), isSupabaseConfigured: () => false });
mockedModules.set("@/lib/employee-work-logs", { closeEmployeeWorkLog: async () => {} });
mockedModules.set("@/lib/cache/localVault", { clearLocalVault: async () => {} });

const { clearStoredAuthTokens } = compileTsModule(
  path.join(process.cwd(), "components/auth/IdleTimer.tsx")
).exports;

function makeStorage(initial) {
  const data = Object.assign({}, initial);
  return Object.assign(data, {
    removeItem(key) {
      delete data[key];
    },
  });
}

const throwingStorage = new Proxy({}, {
  ownKeys() { throw new Error("storage blocked"); },
});
const sessionStore = makeStorage({
  "sb-proj-auth-token": "secret-jwt",
  "sb-proj-auth-token.0": "chunk0",
  "unrelated-key": "keep",
});

const writes = [];
const cookieTarget = {
  get cookie() {
    return "sb-proj-auth-token.0=abc; sb-proj-auth-token.1=def; theme=dark";
  },
  set cookie(val) {
    writes.push(val);
  },
};

clearStoredAuthTokens({
  storages: [throwingStorage, sessionStore],
  cookieTarget,
  isHttps: true,
});

assert.strictEqual(sessionStore["sb-proj-auth-token"], undefined);
assert.strictEqual(sessionStore["sb-proj-auth-token.0"], undefined);
assert.strictEqual(sessionStore["unrelated-key"], "keep");
assert.strictEqual(writes.length, 2);
assert.ok(writes[0].startsWith("sb-proj-auth-token.0=;"));
assert.ok(writes[0].includes("Max-Age=0"));
assert.ok(writes[0].includes("Secure"));
assert.ok(writes[1].startsWith("sb-proj-auth-token.1=;"));
console.log("cookie-cleanup-ok");
"""
        result = run_node_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("cookie-cleanup-ok", result.stdout)

    def test_keepalive_work_log_dispatches_synchronously_with_cached_token(self) -> None:
        script = r"""
const assert = require("assert");

const sessionMap = new Map();
global.sessionStorage = {
  getItem: (k) => (sessionMap.has(k) ? sessionMap.get(k) : null),
  setItem: (k, v) => sessionMap.set(k, String(v)),
  removeItem: (k) => sessionMap.delete(k),
};
const dispatchedEvents = [];
global.window = {
  dispatchEvent: (ev) => dispatchedEvents.push(ev),
};
global.CustomEvent = class CustomEvent {
  constructor(type, init) {
    this.type = type;
    this.detail = init?.detail;
  }
};

process.env.NEXT_PUBLIC_SUPABASE_URL = "https://proj.supabase.co";
process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY = "anon-key";

let getSessionCalls = 0;
mockedModules.set("@/lib/supabase", {
  getBrowserSupabase: () => ({
    auth: {
      getSession: async () => {
        getSessionCalls += 1;
        return { data: { session: { access_token: "fallback-jwt" } }, error: null };
      },
    },
  }),
});

const fetchCalls = [];
let resolveFetch;
global.fetch = (url, init) => {
  fetchCalls.push({ url: String(url), init });
  return new Promise((resolve) => {
    resolveFetch = () => resolve({ ok: true, status: 204 });
  });
};

const {
  closeEmployeeWorkLog,
  setActiveEmployeeWorkLog,
  setEmployeeAccessToken,
} = compileTsModule(path.join(process.cwd(), "lib/employee-work-logs.ts")).exports;

// Future login timestamp tests negative-hour clamping on clock skew
const futureLogin = new Date(Date.now() + 60_000).toISOString();
setActiveEmployeeWorkLog("user-1", futureLogin, { id: "log-1", companyId: "comp-1" });
setEmployeeAccessToken("cached-jwt");

const pending = closeEmployeeWorkLog(true);

// Must have dispatched fetch AND cleared storage synchronously before Promise resolves
assert.strictEqual(fetchCalls.length, 1);
assert.strictEqual(getSessionCalls, 0);
assert.strictEqual(fetchCalls[0].init.keepalive, true);
assert.strictEqual(fetchCalls[0].init.headers.Authorization, "Bearer cached-jwt");
assert.strictEqual(JSON.parse(fetchCalls[0].init.body).total_hours, 0);
assert.strictEqual(global.sessionStorage.getItem("finora-active-work-log-id"), null);

resolveFetch();
await pending;

// Fallback to getSession when cached token is cleared
setActiveEmployeeWorkLog("user-2", new Date(Date.now() - 3_600_000).toISOString(), { id: "log-2", companyId: "comp-1" });
setEmployeeAccessToken(null);
const pendingFallback = closeEmployeeWorkLog(true);
// Yield microtask for getSession fallback
await new Promise((r) => setTimeout(r, 10));
assert.strictEqual(getSessionCalls, 1);
assert.strictEqual(fetchCalls.length, 2);
assert.strictEqual(fetchCalls[1].init.headers.Authorization, "Bearer fallback-jwt");
resolveFetch();
await pendingFallback;
console.log("keepalive-ok");
"""
        result = run_node_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("keepalive-ok", result.stdout)

    def test_serial_task_queue_orders_work_log_transitions_and_recovers(self) -> None:
        script = r"""
const assert = require("assert");
mockedModules.set("react", { useEffect: () => {}, useRef: () => ({}) });
mockedModules.set("sonner", { toast: { error: () => {} } });
mockedModules.set("@/lib/supabase", { getBrowserSupabase: () => ({}) });
mockedModules.set("@/lib/employee-work-logs", {
  closeEmployeeWorkLog: async () => {},
  EMPLOYEE_COMPANY_CHANGED_EVENT: "changed",
  getSelectedEmployeeCompanyId: () => null,
  setActiveEmployeeWorkLog: () => {},
  setEmployeeAccessToken: () => {},
});

const { createSerialTaskQueue } = compileTsModule(
  path.join(process.cwd(), "components/auth/EmployeeActivityTracker.tsx")
).exports;

const enqueue = createSerialTaskQueue();
const trace = [];

const first = enqueue(async () => {
  trace.push("start-1");
  await new Promise((r) => setTimeout(r, 15));
  trace.push("end-1");
});
const second = enqueue(async () => {
  trace.push("start-2");
  throw new Error("transient failure");
}).catch(() => {});
const third = enqueue(async () => {
  trace.push("start-3");
  await new Promise((r) => setTimeout(r, 5));
  trace.push("end-3");
});

await Promise.all([first, second, third]);
assert.deepStrictEqual(trace, ["start-1", "end-1", "start-2", "start-3", "end-3"]);
console.log("queue-ok");
"""
        result = run_node_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("queue-ok", result.stdout)

    def test_logout_button_aborts_cleanly_when_hook_returns_false(self) -> None:
        script = r"""
const assert = require("assert");
const pushed = [];
let signOutCalls = 0;
let vaultClears = 0;

mockedModules.set("react/jsx-runtime", {
  jsx: (type, props) => ({ type, props }),
  jsxs: (type, props) => ({ type, props }),
});
mockedModules.set("lucide-react", { LogOut: () => null });
mockedModules.set("next/navigation", {
  useRouter: () => ({
    push: (href) => pushed.push(href),
    refresh: () => pushed.push("refresh"),
  }),
});
mockedModules.set("sonner", { toast: { error: () => {} } });
mockedModules.set("@/lib/supabase", {
  getSupabase: () => ({
    auth: {
      signOut: async () => {
        signOutCalls += 1;
        return { error: null };
      },
    },
  }),
});
mockedModules.set("@/lib/cache/localVault", {
  clearLocalVault: async () => {
    vaultClears += 1;
  },
});

const { LogoutButton } = compileTsModule(
  path.join(process.cwd(), "components/LogoutButton.tsx")
).exports;

const cancelledEl = LogoutButton({ onBeforeLogout: async () => false });
await cancelledEl.props.onClick();
assert.strictEqual(signOutCalls, 0);
assert.strictEqual(vaultClears, 0);
assert.strictEqual(pushed.length, 0);

const allowedEl = LogoutButton({});
await allowedEl.props.onClick();
assert.strictEqual(signOutCalls, 1);
assert.strictEqual(vaultClears, 1);
assert.deepStrictEqual(pushed, ["/login", "refresh"]);
console.log("logout-hook-ok");
"""
        result = run_node_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("logout-hook-ok", result.stdout)

    def test_employee_page_clears_vault_and_guards_status_badge(self) -> None:
        employee_page = (ROOT / "app" / "employee" / "page.tsx").read_text(encoding="utf-8")
        self.assertIn("clearLocalVault", employee_page)
        self.assertIn("statusBadgeStyle", employee_page)


if __name__ == "__main__":
    unittest.main()
