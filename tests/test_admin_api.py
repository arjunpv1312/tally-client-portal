import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def run_node_admin_test(test_body: str) -> subprocess.CompletedProcess[str]:
    harness = r"""
const fs = require("fs");
const path = require("path");
const Module = require("module");
const ts = require(path.join(process.cwd(), "node_modules/typescript"));

const compiledCache = new Map();
let mockSupabaseFactory = () => {
  throw new Error("mockSupabaseFactory was not configured");
};

function compileTsModule(filePath) {
  if (compiledCache.has(filePath)) return compiledCache.get(filePath);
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
  compiledCache.set(filePath, mod);
  mod._compile(output, filePath);
  return mod;
}

const originalLoad = Module._load;
Module._load = function (request, parent, isMain) {
  if (request === "server-only") {
    return {};
  }
  if (request === "@/lib/supabase-admin") {
    return {
      getAdminSupabase: () => mockSupabaseFactory(),
    };
  }
  if (request.startsWith("@/")) {
    const target = path.join(process.cwd(), request.slice(2)) + ".ts";
    return compileTsModule(target).exports;
  }
  return originalLoad.call(this, request, parent, isMain);
};

function loadRoute(relativePath) {
  return compileTsModule(path.join(process.cwd(), relativePath)).exports;
}

function makeSupabaseMock(overrides = {}) {
  const auditInserts = [];
  const rpcCalls = [];
  const profileUpserts = [];
  const profileDeletes = [];
  const assignmentInserts = [];
  const deletedAuthUsers = [];

  const mock = {
    auditInserts,
    rpcCalls,
    profileUpserts,
    profileDeletes,
    assignmentInserts,
    deletedAuthUsers,
    auth: {
      getUser: async (token) => {
        if (overrides.getUser) return overrides.getUser(token);
        if (token === "valid-admin-token") {
          return { data: { user: { id: "11111111-1111-4111-8111-111111111111" } }, error: null };
        }
        return { data: { user: null }, error: { message: "Invalid JWT" } };
      },
      admin: {
        createUser: async (payload) => {
          if (overrides.createUser) return overrides.createUser(payload);
          return {
            data: { user: { id: "22222222-2222-4222-8222-222222222222" } },
            error: null,
          };
        },
        deleteUser: async (userId) => {
          deletedAuthUsers.push(userId);
          if (overrides.deleteUser) return overrides.deleteUser(userId);
          return { error: null };
        },
      },
    },
    from: (table) => {
      if (table === "profiles") {
        return {
          select: () => ({
            eq: (_col, id) => ({
              returns: () => ({
                maybeSingle: async () => {
                  if (overrides.selectProfile) return overrides.selectProfile(id);
                  return { data: { role: "admin", email: "user@example.com" }, error: null };
                },
              }),
            }),
          }),
          upsert: async (row) => {
            profileUpserts.push(row);
            if (overrides.upsertProfile) return overrides.upsertProfile(row);
            return { error: null };
          },
          delete: () => ({
            eq: async (_col, id) => {
              profileDeletes.push(id);
              return { error: null };
            },
          }),
        };
      }
      if (table === "companies") {
        return {
          select: () => ({
            eq: (_col, id) => ({
              returns: () => ({
                maybeSingle: async () => {
                  if (overrides.selectCompany) return overrides.selectCompany(id);
                  return { data: { id }, error: null };
                },
              }),
            }),
          }),
        };
      }
      if (table === "company_employees") {
        return {
          insert: async (row) => {
            assignmentInserts.push(row);
            if (overrides.insertAssignment) return overrides.insertAssignment(row);
            return { error: null };
          },
        };
      }
      if (table === "audit_logs") {
        return {
          insert: async (row) => {
            auditInserts.push(row);
            return { error: null };
          },
        };
      }
      throw new Error(`Unexpected table: ${table}`);
    },
    rpc: async (fn, params) => {
      rpcCalls.push({ fn, params });
      if (overrides.rpc) return overrides.rpc(fn, params);
      return { error: null };
    },
  };
  mockSupabaseFactory = () => mock;
  return mock;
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


class AdminApiRouteTests(unittest.TestCase):
    def test_admin_routes_enforce_auth_and_admin_role(self) -> None:
        script = r"""
const assert = require("assert");
const createRoute = loadRoute("app/api/admin/create-user/route.ts");
const deleteRoute = loadRoute("app/api/admin/delete-user/route.ts");
const revokeRoute = loadRoute("app/api/admin/revoke-access/route.ts");

makeSupabaseMock();

for (const mod of [createRoute, deleteRoute, revokeRoute]) {
  const noAuth = await mod.POST(new Request("https://example.test/api", { method: "POST", body: "{}" }));
  assert.strictEqual(noAuth.status, 401);

  const badAuth = await mod.POST(new Request("https://example.test/api", {
    method: "POST",
    headers: { authorization: "Bearer bad-token" },
    body: "{}",
  }));
  assert.strictEqual(badAuth.status, 401);
}

makeSupabaseMock({
  selectProfile: async () => ({ data: { role: "employee" }, error: null }),
});

for (const mod of [createRoute, deleteRoute, revokeRoute]) {
  const forbidden = await mod.POST(new Request("https://example.test/api", {
    method: "POST",
    headers: { authorization: "Bearer valid-admin-token" },
    body: "{}",
  }));
  assert.strictEqual(forbidden.status, 403);
}
console.log("auth-ok");
"""
        result = run_node_admin_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("auth-ok", result.stdout)

    def test_create_user_validation_sanitization_and_audit_log(self) -> None:
        script = r"""
const assert = require("assert");
const { POST } = loadRoute("app/api/admin/create-user/route.ts");
const companyUuid = "33333333-3333-4333-8333-333333333333";

let mock = makeSupabaseMock();

// Company user without company_id must be rejected
let res = await POST(new Request("https://example.test/api/admin/create-user", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({
    email: "client@example.com",
    password: "Password123!",
    full_name: "Client User",
    role: "company",
  }),
}));
assert.strictEqual(res.status, 400);

// Admin user with company_id must be rejected
res = await POST(new Request("https://example.test/api/admin/create-user", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({
    email: "admin2@example.com",
    password: "Password123!",
    full_name: "Admin Two",
    role: "admin",
    company_id: companyUuid,
  }),
}));
assert.strictEqual(res.status, 400);

// Overlong password must be rejected
res = await POST(new Request("https://example.test/api/admin/create-user", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({
    email: "emp@example.com",
    password: "x".repeat(129),
    full_name: "Emp User",
    role: "employee",
  }),
}));
assert.strictEqual(res.status, 400);

// Internal database error must not leak raw PostgreSQL messages and must roll back auth user
mock = makeSupabaseMock({
  upsertProfile: async () => ({ error: { message: 'duplicate key value violates unique constraint "profiles_pkey"' } }),
});
res = await POST(new Request("https://example.test/api/admin/create-user", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({
    email: "emp@example.com",
    password: "Password123!",
    full_name: "Emp User",
    role: "employee",
  }),
}));
assert.strictEqual(res.status, 500);
const errPayload = await res.json();
assert.strictEqual(errPayload.error, "Unable to create user profile.");
assert.ok(!JSON.stringify(errPayload).includes("profiles_pkey"));
assert.strictEqual(mock.deletedAuthUsers.length, 1);

// Valid client company creation persists company_id and records audit log without password
mock = makeSupabaseMock();
res = await POST(new Request("https://example.test/api/admin/create-user", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({
    email: "Client@Example.com",
    password: "SuperSecretPassword!",
    full_name: "Client User",
    role: "company",
    company_id: companyUuid,
  }),
}));
assert.strictEqual(res.status, 201);
assert.strictEqual(mock.profileUpserts.length, 1);
assert.strictEqual(mock.profileUpserts[0].email, "client@example.com");
assert.strictEqual(mock.profileUpserts[0].company_id, companyUuid);
assert.strictEqual(mock.auditInserts.length, 1);
assert.strictEqual(mock.auditInserts[0].action, "admin_user_created");
assert.ok(!JSON.stringify(mock.auditInserts[0]).includes("SuperSecretPassword!"));
console.log("create-ok");
"""
        result = run_node_admin_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("create-ok", result.stdout)

    def test_delete_user_self_protection_sanitization_and_audit_log(self) -> None:
        script = r"""
const assert = require("assert");
const { POST, DELETE } = loadRoute("app/api/admin/delete-user/route.ts");

let mock = makeSupabaseMock();
let res = await POST(new Request("https://example.test/api/admin/delete-user", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({ user_id: "11111111-1111-4111-8111-111111111111" }),
}));
assert.strictEqual(res.status, 400);

mock = makeSupabaseMock({
  deleteUser: async () => ({ error: { message: "internal foreign key failure on table x" } }),
});
res = await DELETE(new Request("https://example.test/api/admin/delete-user", {
  method: "DELETE",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({ user_id: "22222222-2222-4222-8222-222222222222" }),
}));
assert.strictEqual(res.status, 500);
const errPayload = await res.json();
assert.strictEqual(errPayload.error, "Unable to delete user account.");

mock = makeSupabaseMock();
res = await POST(new Request("https://example.test/api/admin/delete-user", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({ user_id: "22222222-2222-4222-8222-222222222222" }),
}));
assert.strictEqual(res.status, 200);
assert.strictEqual(mock.auditInserts.length, 1);
assert.strictEqual(mock.auditInserts[0].action, "admin_user_deleted");
assert.strictEqual(mock.auditInserts[0].entity_id, "22222222-2222-4222-8222-222222222222");
console.log("delete-ok");
"""
        result = run_node_admin_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("delete-ok", result.stdout)

    def test_revoke_access_rpc_audit_and_payload_limit(self) -> None:
        script = r"""
const assert = require("assert");
const { POST } = loadRoute("app/api/admin/revoke-access/route.ts");
const assignmentId = "44444444-4444-4444-8444-444444444444";
const userId = "55555555-5555-4555-8555-555555555555";
const companyId = "66666666-6666-4666-8666-666666666666";

let mock = makeSupabaseMock();
let res = await POST(new Request("https://example.test/api/admin/revoke-access", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({ assignment_id: assignmentId }),
}));
assert.strictEqual(res.status, 200);
assert.strictEqual(mock.rpcCalls[0].fn, "revoke_employee_assignment");
assert.strictEqual(mock.auditInserts.length, 1);
assert.strictEqual(mock.auditInserts[0].action, "admin_access_revoked");

mock = makeSupabaseMock();
res = await POST(new Request("https://example.test/api/admin/revoke-access", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({ user_id: userId, company_id: companyId }),
}));
assert.strictEqual(res.status, 200);
assert.strictEqual(mock.rpcCalls[0].fn, "revoke_employee_access");
assert.strictEqual(mock.auditInserts.length, 1);
assert.strictEqual(mock.auditInserts[0].entity_id, userId);

// Oversized payload is rejected with 413
res = await POST(new Request("https://example.test/api/admin/revoke-access", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({ user_id: userId, pad: "a".repeat(70000) }),
}));
assert.strictEqual(res.status, 413);

// RPC error does not leak internal database details
mock = makeSupabaseMock({
  rpc: async () => ({ error: { message: "permission denied for relation company_employees" } }),
});
res = await POST(new Request("https://example.test/api/admin/revoke-access", {
  method: "POST",
  headers: { authorization: "Bearer valid-admin-token", "content-type": "application/json" },
  body: JSON.stringify({ assignment_id: assignmentId }),
}));
assert.strictEqual(res.status, 500);
const errPayload = await res.json();
assert.strictEqual(errPayload.error, "Unable to revoke assignment.");
console.log("revoke-ok");
"""
        result = run_node_admin_test(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("revoke-ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
