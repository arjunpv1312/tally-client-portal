import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.verify_pipeline import (
    VerificationError,
    assert_zero_test_residue,
    contains_test_marker,
    run_live_rls_check,
    run_data_integrity_audit,
    rest_request,
)


class VerifyPipelineTests(unittest.TestCase):
    def test_read_only_integrity_audit_counts_duplicates_without_mutation(self) -> None:
        open_logs = [
            {"user_id": "user-1", "company_id": "company-1", "logout_time": None},
            {"user_id": "user-1", "company_id": "company-1", "logout_time": None},
        ]
        running_syncs = [
            {"company_id": "company-1", "status": "running", "started_at": "2000-01-01T00:00:00Z"},
            {"company_id": "company-1", "status": "running", "started_at": "2000-01-01T00:00:00Z"},
        ]
        assignments = [
            {"employee_id": "user-1", "user_id": "user-1"},
            {"employee_id": "user-2", "user_id": "user-3"},
        ]

        with (
            patch("scripts.verify_pipeline.table_exists", side_effect=lambda table: table in {"employee_work_logs", "sync_runs", "company_employees"}),
            patch("scripts.verify_pipeline.get_rows", side_effect=lambda table, _query: (
                open_logs if table == "employee_work_logs"
                else running_syncs if table == "sync_runs"
                else assignments
            )),
            patch("scripts.verify_pipeline.assert_zero_test_residue", return_value={
                "companies": 0,
                "vouchers": 0,
                "employee_work_logs": 0,
                "sync_runs": 0,
                "profiles": 0,
            }),
        ):
            audit = run_data_integrity_audit()

        self.assertEqual(audit["duplicate_open_work_logs"], 1)
        self.assertEqual(audit["duplicate_running_syncs"], 1)
        self.assertEqual(audit["stale_running_syncs"], 2)
        self.assertEqual(audit["assignment_user_id_mismatches"], 1)

    def test_live_rls_verifier_requires_anon_key(self) -> None:
        with (
            patch("scripts.verify_pipeline.ANON_KEY", ""),
            patch("scripts.verify_pipeline.rest_request") as rest_request,
        ):
            with self.assertRaisesRegex(
                VerificationError,
                "NEXT_PUBLIC_SUPABASE_ANON_KEY",
            ):
                run_live_rls_check()
        rest_request.assert_not_called()

    def test_user_rest_request_keeps_anon_api_key_and_user_bearer_separate(self) -> None:
        response = unittest.mock.Mock()
        response.__enter__ = unittest.mock.Mock(return_value=response)
        response.__exit__ = unittest.mock.Mock(return_value=False)
        response.status = 200
        response.read.return_value = b"[]"
        with (
            patch("scripts.verify_pipeline.SUPABASE_URL", "https://project.example"),
            patch("scripts.verify_pipeline.SERVICE_KEY", "service-key"),
            patch("scripts.verify_pipeline.urllib.request.urlopen", return_value=response) as urlopen,
        ):
            rest_request(
                "GET",
                "/rest/v1/vouchers",
                api_key="anon-key",
                bearer_token="user-access-token",
            )

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header("Apikey"), "anon-key")
        self.assertEqual(request.get_header("Authorization"), "Bearer user-access-token")

    def test_schema_enables_rls_and_defines_role_policies(self) -> None:
        root = Path(__file__).resolve().parent.parent
        schema = (root / "supabase" / "schema.sql").read_text(encoding="utf-8")

        for table in (
            "profiles",
            "companies",
            "company_employees",
            "employee_work_logs",
            "vouchers",
            "financial_summaries",
            "sync_runs",
        ):
            self.assertIn(
                f"alter table public.{table} enable row level security;",
                schema,
            )

        self.assertIn(
            'create policy "Employees can read own work logs"',
            schema,
        )
        self.assertIn(
            'create policy "Users can read authorized company vouchers"',
            schema,
        )
        self.assertIn(
            'create policy "Employees can update own work logs"',
            schema,
        )

    def test_work_log_schema_restricts_updates_server_side(self) -> None:
        root = Path(__file__).resolve().parent.parent
        schema = (root / "supabase" / "schema.sql").read_text(encoding="utf-8")

        self.assertIn(
            "create or replace function public.protect_employee_work_log_update()",
            schema,
        )
        self.assertIn("old.logout_time is not null", schema)
        self.assertIn("new.company_id <> old.company_id", schema)
        self.assertIn("new.login_time <> old.login_time", schema)
        self.assertIn("revoke update on table public.employee_work_logs", schema)
        self.assertIn("grant update (", schema)

    def test_role_redirects_and_route_scope_match(self) -> None:
        root = Path(__file__).resolve().parent.parent
        script = r"""
const fs = require("fs");
const path = require("path");
const ts = require(path.join(process.cwd(), "node_modules/typescript"));
const sourcePath = path.join(process.cwd(), "lib/auth-redirect.ts");
const source = fs.readFileSync(sourcePath, "utf8");
const output = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }
}).outputText;
const Module = require("module");
const mod = new Module(sourcePath, module);
mod.paths = Module._nodeModulePaths(process.cwd());
mod._compile(output, sourcePath + ".js");
const { tabToExpectedRole, redirectPathForRole, isPathAllowedForRole } = mod.exports;
const expected = {
  admin: "/admin",
  employee: "/employee",
  company: "/dashboard",
};
for (const [role, path] of Object.entries(expected)) {
  if (redirectPathForRole(role) !== path) throw new Error(`wrong redirect: ${role}`);
  if (!isPathAllowedForRole(path, role)) throw new Error(`root denied: ${role}`);
  if (!isPathAllowedForRole(path + "/nested", role)) throw new Error(`nested denied: ${role}`);
  if (isPathAllowedForRole("/other", role)) throw new Error(`wrong route allowed: ${role}`);
}
if (tabToExpectedRole("client") !== "company") throw new Error("client role mismatch");
console.log("role-route contract passed");
"""
        completed = subprocess.run(
            ["node", "-e", script],
            cwd=root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("role-route contract passed", completed.stdout)

    def test_proxy_uses_shared_role_route_contract(self) -> None:
        root = Path(__file__).resolve().parent.parent
        proxy = (root / "proxy.ts").read_text(encoding="utf-8")

        self.assertIn("isPathAllowedForRole", proxy)
        self.assertIn("redirectPathForRole", proxy)
        self.assertIn('"/admin/:path*"', proxy)
        self.assertIn('"/employee/:path*"', proxy)
        self.assertIn('"/dashboard/:path*"', proxy)

    def test_dashboard_loaders_use_server_side_pages(self) -> None:
        root = Path(__file__).resolve().parent.parent
        dashboard = (root / "app" / "dashboard" / "page.tsx").read_text(
            encoding="utf-8"
        )
        gst_page = (
            root / "app" / "dashboard" / "gst" / "page.tsx"
        ).read_text(encoding="utf-8")

        self.assertIn(".range(pageOffset, pageOffset + 499)", dashboard)
        self.assertIn("pageOffset += 500", dashboard)
        self.assertIn("pageOffset < 5000", dashboard)
        self.assertIn(".range(pageOffset, pageOffset + 499)", gst_page)
        self.assertIn("pageOffset += 500", gst_page)

    def test_confirmed_schema_uses_no_legacy_assignment_fallbacks(self) -> None:
        root = Path(__file__).resolve().parent.parent
        files = [
            root / "app" / "admin" / "page.tsx",
            root / "app" / "employee" / "page.tsx",
            root / "app" / "api" / "admin" / "create-user" / "route.ts",
            root / "app" / "api" / "admin" / "revoke-access" / "route.ts",
            root / "components" / "auth" / "EmployeeActivityTracker.tsx",
        ]
        source = "\n".join(path.read_text(encoding="utf-8") for path in files)

        self.assertNotIn("schema cache", source)
        self.assertNotIn("could not find", source)
        self.assertNotIn("legacyAssignment", source)
        self.assertNotIn("legacyDeleteQuery", source)

    def test_schema_contracts_cover_level2_findings(self) -> None:
        root = Path(__file__).resolve().parent.parent
        schema = (root / "supabase" / "schema.sql").read_text(encoding="utf-8")
        revoke_route = (
            root / "app" / "api" / "admin" / "revoke-access" / "route.ts"
        ).read_text(encoding="utf-8")

        self.assertIn(
            "employee_work_logs_one_open_per_company_idx",
            schema,
        )
        self.assertIn("sync_runs_one_running_per_company_idx", schema)
        self.assertIn("revoke_employee_assignment", schema)
        self.assertIn("revoke_employee_access", schema)
        self.assertEqual(
            schema.count(
                "if auth.role() <> 'service_role' and not public.is_admin() then"
            ),
            2,
        )
        self.assertIn("company_employees_user_matches_employee", schema)
        self.assertIn("enforce_company_employee_role", schema)
        self.assertIn("trg_enforce_company_employee_role", schema)
        self.assertEqual(schema.count("logout_time = now()"), 2)
        self.assertIn("revoke_employee_assignment", revoke_route)
        self.assertIn("revoke_employee_access", revoke_route)

    def test_schema_hardens_assignment_and_work_log_boundaries(self) -> None:
        root = Path(__file__).resolve().parent.parent
        schema = (root / "supabase" / "schema.sql").read_text(encoding="utf-8")

        assignment_policy = schema.split(
            'create policy "Users can read own company assignments"', 1
        )[1].split(";", 1)[0]
        self.assertIn("employee_id = auth.uid()", assignment_policy)
        self.assertNotIn("profiles.company_id", assignment_policy)

        work_log_update_policy = schema.split(
            'create policy "Employees can update own work logs"', 1
        )[1].split(";", 1)[0]
        self.assertIn("from public.company_employees", work_log_update_policy)
        self.assertIn("company_employees.employee_id = auth.uid()", work_log_update_policy)

    def test_voucher_table_exposes_accessible_navigation(self) -> None:
        root = Path(__file__).resolve().parent.parent
        voucher_table = (
            root / "components" / "dashboard" / "VoucherTable.tsx"
        ).read_text(encoding="utf-8")
        date_filter = (
            root / "components" / "dashboard" / "DateFilter.tsx"
        ).read_text(encoding="utf-8")

        self.assertIn('aria-label="Voucher table pagination"', voucher_table)
        self.assertIn('aria-label="Go to previous voucher page"', voucher_table)
        self.assertIn('aria-label="Go to next voucher page"', voucher_table)
        self.assertIn("<caption", voucher_table)
        self.assertIn("focus-visible:outline", voucher_table)
        self.assertIn("focus-visible:outline", date_filter)

    def test_zero_residue_integrity_check_passes_without_live_supabase(self) -> None:
        with (
            patch("scripts.verify_pipeline.table_exists", return_value=True),
            patch("scripts.verify_pipeline.get_rows", return_value=[]),
        ):
            residue = assert_zero_test_residue()
        self.assertTrue(residue)
        self.assertTrue(all(count == 0 for count in residue.values()))

    def test_zero_residue_integrity_check_rejects_test_company(self) -> None:
        def rows_for_table(table: str, _query: dict[str, str]) -> list[dict[str, str]]:
            return (
                [{"id": "test-company", "name": "__TALLYSYNC_E2E_TEST__"}]
                if table == "companies"
                else []
            )

        with (
            patch("scripts.verify_pipeline.table_exists", return_value=True),
            patch("scripts.verify_pipeline.get_rows", side_effect=rows_for_table),
        ):
            with self.assertRaisesRegex(
                VerificationError, "Test data residue remains"
            ):
                assert_zero_test_residue()

    def test_forecasting_and_worker_fallback_are_stable(self) -> None:
        root = Path(__file__).resolve().parent.parent
        script = r"""
const fs = require("fs");
const path = require("path");
const ts = require(path.join(process.cwd(), "node_modules/typescript"));
const sourcePath = path.join(process.cwd(), "lib/analytics/forecasting.ts");
const source = fs.readFileSync(sourcePath, "utf8");
const output = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }
}).outputText;
const Module = require("module");
const mod = new Module(sourcePath, module);
mod.paths = Module._nodeModulePaths(process.cwd());
mod._compile(output, sourcePath + ".js");
const calculate = mod.exports.calculateForecast;
const vouchers = [
  {voucher_type:"sales", voucher_date:"2026-11-01", total_amount:100, sales_amount:100, cgst_amount:9},
  {voucher_type:"sales", voucher_date:"2026-11-15", total_amount:120, sales_amount:120, cgst_amount:10},
  {voucher_type:"purchase", voucher_date:"2026-11-10", total_amount:60, purchase_amount:60, cgst_amount:5},
];
const first = calculate(vouchers);
const second = calculate(vouchers);
if (JSON.stringify(first) !== JSON.stringify(second)) throw new Error("forecast is not deterministic");
if (!(first.revenue[30].expected >= 0 && first.expenses[30].expected >= 0)) throw new Error("invalid forecast");
console.log(JSON.stringify(first));
"""
        completed = subprocess.run(["node", "-e", script], cwd=root, capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_financial_engine_calculates_working_capital_and_flags(self) -> None:
        root = Path(__file__).resolve().parent.parent
        script = r"""
const fs = require("fs");
const path = require("path");
const ts = require(path.join(process.cwd(), "node_modules/typescript"));
const Module = require("module");
const sourcePath = path.join(process.cwd(), "lib/analytics/financialEngine.ts");
const source = fs.readFileSync(sourcePath, "utf8");
const output = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }
}).outputText;
const mod = new Module(sourcePath, module);
mod.paths = Module._nodeModulePaths(process.cwd());
mod._compile(output, sourcePath + ".js");
const calculate = mod.exports.calculateFinancialMetrics;
const vouchers = [
  {id:"1", company_id:"a", voucher_number:"DUP", voucher_type:"sales", voucher_date:"2026-10-01", party_name:"Client", party_gstin:"GST1", total_amount:60000, sales_amount:60000},
  {id:"2", company_id:"a", voucher_number:"DUP", voucher_type:"sales", voucher_date:"2026-10-02", party_name:"Client", party_gstin:"GST1", total_amount:100, sales_amount:100},
  {id:"3", company_id:"a", voucher_number:"B2B", voucher_type:"sales", voucher_date:"2026-10-03", total_amount:75000, sales_amount:75000},
  {id:"4", company_id:"a", voucher_number:"PAY", voucher_type:"payment", voucher_date:"2026-10-04", total_amount:200, amount:200},
  {id:"5", company_id:"a", voucher_number:"OUTLIER", voucher_type:"sales", voucher_date:"2026-10-05", party_name:"Client", party_gstin:"GST2", total_amount:1000000, sales_amount:1000000},
];
for (let index = 0; index < 30; index += 1) {
  vouchers.push({id:`low-${index}`, company_id:"a", voucher_number:`LOW-${index}`, voucher_type:"sales", voucher_date:"2026-10-06", party_name:"Client", party_gstin:"GST3", total_amount:1000, sales_amount:1000});
}
vouchers.push({id:"outlier", company_id:"a", voucher_number:"OUTLIER-2", voucher_type:"sales", voucher_date:"2026-10-07", party_name:"Client", party_gstin:"GST4", total_amount:10000000, sales_amount:10000000});
const result = calculate(vouchers);
if (result.workingCapital <= 0) throw new Error("working capital mismatch");
if (!result.duplicateVoucherNumbers.includes("DUP")) throw new Error("duplicate not detected");
if (!result.flags.some((flag) => flag.code === "HIGH_VALUE_B2B_MISSING_PARTY")) throw new Error("B2B flag missing");
if (result.amountOutliers < 1) throw new Error("statistical outlier missing");
console.log(JSON.stringify({workingCapital: result.workingCapital, duplicates: result.duplicateVoucherNumbers.length, flags: result.flags.length}));
"""
        completed = subprocess.run(
            ["node", "-e", script],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("workingCapital", completed.stdout)
    def test_test_marker_matches_e2e_and_legacy_ids(self) -> None:
        self.assertTrue(contains_test_marker("__TALLYSYNC_E2E_TEST__ Corp"))
        self.assertTrue(contains_test_marker("TEST_BATCH_001"))
        self.assertTrue(contains_test_marker("Purchase TEST 001"))

    def test_test_marker_does_not_match_contest_word(self) -> None:
        self.assertFalse(contains_test_marker("Contest Supplies"))


if __name__ == "__main__":
    unittest.main()
