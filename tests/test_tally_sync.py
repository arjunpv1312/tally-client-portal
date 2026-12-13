import gzip
import json
import os
import ssl
import unittest
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import Request
from unittest.mock import Mock, patch

from tally_sync import (
    _OPENER_CACHE,
    _NoRedirectHandler,
    SyncError,
    _load_env_file,
    _http_request,
    _read_sync_state,
    _resolve_sync_window,
    _summary_row,
    _write_sync_state,
    _supabase_upsert,
    _start_sync_run,
    _company_id_from_environment,
    _deduplicate_vouchers,
    _deduplicate_voucher_rows,
    _batch_payload_hash,
    _adaptive_poll_interval,
    _retry_delay,
    _voucher_row,
    _validate_supabase_url,
    _validate_tally_url,
    _tally_url_from_environment,
    build_daybook_request,
    main,
    parse_daybook_xml,
    parse_daybook_xml_stream,
    run_daemon,
    summarize_vouchers,
)


DAYBOOK_XML = b"""<?xml version="1.0"?>
<ENVELOPE>
  <BODY><DATA><TALLYMESSAGE>
    <VOUCHER VCHTYPE="Sales">
      <DATE>20261015</DATE><MASTERID>sales-1</MASTERID>
      <VOUCHERNUMBER>S-001</VOUCHERNUMBER><PARTYLEDGERNAME>Client A</PARTYLEDGERNAME>
      <AMOUNT>-118.00</AMOUNT>
      <ALLLEDGERENTRIES.LIST><LEDGERNAME>Sales</LEDGERNAME><AMOUNT>-100.00</AMOUNT></ALLLEDGERENTRIES.LIST>
      <ALLLEDGERENTRIES.LIST><LEDGERNAME>CGST Output</LEDGERNAME><AMOUNT>-9.00</AMOUNT></ALLLEDGERENTRIES.LIST>
      <ALLLEDGERENTRIES.LIST><LEDGERNAME>SGST Output</LEDGERNAME><AMOUNT>-9.00</AMOUNT></ALLLEDGERENTRIES.LIST>
    </VOUCHER>
    <VOUCHER VCHTYPE="Purchase">
      <DATE>20261020</DATE><MASTERID>purchase-1</MASTERID>
      <VOUCHERNUMBER>P-001</VOUCHERNUMBER><AMOUNT>236.00</AMOUNT>
      <ALLLEDGERENTRIES.LIST><LEDGERNAME>Purchases</LEDGERNAME><AMOUNT>200.00</AMOUNT></ALLLEDGERENTRIES.LIST>
      <ALLLEDGERENTRIES.LIST><LEDGERNAME>CGST Input</LEDGERNAME><AMOUNT>18.00</AMOUNT></ALLLEDGERENTRIES.LIST>
      <ALLLEDGERENTRIES.LIST><LEDGERNAME>SGST Input</LEDGERNAME><AMOUNT>18.00</AMOUNT></ALLLEDGERENTRIES.LIST>
    </VOUCHER>
    <VOUCHER VCHTYPE="Payment">
      <DATE>20261021</DATE><MASTERID>payment-1</MASTERID>
      <VOUCHERNUMBER>PAY-001</VOUCHERNUMBER><AMOUNT>50.00</AMOUNT>
      <ALLLEDGERENTRIES.LIST><LEDGERNAME>Office Rent</LEDGERNAME><AMOUNT>50.00</AMOUNT></ALLLEDGERENTRIES.LIST>
    </VOUCHER>
    <VOUCHER VCHTYPE="Journal"><DATE>20261022</DATE><MASTERID>journal-1</MASTERID></VOUCHER>
  </TALLYMESSAGE></DATA></BODY>
</ENVELOPE>
"""


class TallySyncTests(unittest.TestCase):
    def test_batch_payload_hash_is_deterministic_and_signed(self) -> None:
        rows = [
            {
                "tally_voucher_id": "b",
                "voucher_date": "2026-10-02",
                "total_amount": "20",
                "party_name": "Client B",
                "raw_ledger_entries": [{"ledger_name": "Sales", "amount": "-20"}],
            },
            {
                "tally_voucher_id": "a",
                "voucher_date": "2026-10-01",
                "total_amount": "10",
                "party_name": "Client A",
                "raw_ledger_entries": [{"ledger_name": "Sales", "amount": "-10"}],
            },
        ]
        reversed_rows = list(reversed(rows))
        first = _batch_payload_hash(rows)
        second = _batch_payload_hash(reversed_rows)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)
        int(first, 16)

    def test_batch_payload_hash_detects_business_field_changes(self) -> None:
        row = {
            "tally_voucher_id": "sales-1",
            "voucher_date": "2026-10-15",
            "party_name": "Client A",
            "narration": "Original narration",
            "total_amount": "118",
            "cgst_amount": "9",
            "sgst_amount": "9",
            "raw_ledger_entries": [{"ledger_name": "Sales", "amount": "-100"}],
        }
        original = _batch_payload_hash([row])
        changed = dict(row, narration="Changed narration")
        changed_party = dict(row, party_name="Client B")
        changed_tax = dict(row, cgst_amount="10")
        metadata_only = dict(row, updated_at="2026-12-10T18:57:01+05:30")

        self.assertNotEqual(original, _batch_payload_hash([changed]))
        self.assertNotEqual(original, _batch_payload_hash([changed_party]))
        self.assertNotEqual(original, _batch_payload_hash([changed_tax]))
        self.assertEqual(original, _batch_payload_hash([metadata_only]))

    def test_adaptive_polling_bursts_then_returns_to_idle(self) -> None:
        self.assertEqual(_adaptive_poll_interval(3, 1800), 300)
        self.assertEqual(_adaptive_poll_interval(0, 1800), 1800)

    def test_supabase_upsert_gzips_large_payloads(self) -> None:
        rows = [
            {"company_id": "company-1", "narration": "x" * 3000}
            for _ in range(2)
        ]
        with patch("tally_sync._http_request", return_value=b"") as http_request:
            transmitted = _supabase_upsert(
                "https://project.example",
                "service-key",
                "vouchers",
                "company_id,tally_voucher_id",
                rows,
                0,
                1,
            )
        request = http_request.call_args.args[0]
        self.assertEqual(request.get_header("Content-encoding"), "gzip")
        self.assertEqual(transmitted, len(request.data))

    def test_start_sync_run_rejects_an_active_company_run(self) -> None:
        active_rows = json.dumps([{"id": "existing-run"}]).encode("utf-8")
        with patch("tally_sync._http_request", side_effect=[b"", active_rows]):
            with self.assertRaisesRegex(
                SyncError,
                "Another sync run is already active",
            ):
                _start_sync_run(
                    "https://project.example",
                    "service-key",
                    "company-1",
                    "worker-1",
                    0,
                    1,
                )

    def test_streaming_parser_handles_multiple_vouchers(self) -> None:
        vouchers = parse_daybook_xml(DAYBOOK_XML)
        self.assertEqual(len(vouchers), 3)
        self.assertEqual(
            {voucher.tally_voucher_id for voucher in vouchers},
            {"sales-1", "purchase-1", "payment-1"},
        )
        streamed = parse_daybook_xml_stream(BytesIO(DAYBOOK_XML))
        self.assertEqual(
            {voucher.tally_voucher_id for voucher in streamed},
            {"sales-1", "purchase-1", "payment-1"},
        )

    def test_duplicate_vouchers_are_deduplicated_by_company_and_tally_id(self) -> None:
        vouchers = parse_daybook_xml(DAYBOOK_XML)
        duplicate = vouchers[0]
        deduplicated = _deduplicate_vouchers(
            "company-1",
            [duplicate, duplicate],
        )
        self.assertEqual(len(deduplicated), 1)
        rows = [_voucher_row("company-1", duplicate), _voucher_row("company-1", duplicate)]
        deduplicated_rows = _deduplicate_voucher_rows("company-1", rows)
        self.assertEqual(len(deduplicated_rows), 1)

    def test_retry_delay_uses_exponential_backoff_and_jitter(self) -> None:
        with (
            patch("tally_sync.random.uniform", return_value=0.25) as jitter,
            patch("tally_sync.time.sleep") as sleep,
        ):
            _retry_delay(2)
        jitter.assert_called_once_with(0, 0.5)
        sleep.assert_called_once_with(2.25)

    def test_builds_daybook_request_with_company_and_dates(self) -> None:
        request = build_daybook_request(
            "Client & Sons", date(2026, 4, 1), date(2026, 10, 31)
        )
        self.assertIn(b"Client &amp; Sons", request)
        self.assertIn(b"<SVFROMDATE>20260401</SVFROMDATE>", request)
        self.assertIn(b"<SVTODATE>20261031</SVTODATE>", request)

    def test_parses_vouchers_tax_and_configured_expense_ledgers(self) -> None:
        vouchers = parse_daybook_xml(
            DAYBOOK_XML, expense_ledger_names={"Office Rent"}
        )
        self.assertEqual(
            [voucher.voucher_type for voucher in vouchers],
            ["sales", "purchase", "payment"],
        )
        sales, purchase, payment = vouchers
        self.assertEqual(sales.sales_amount, Decimal("100.00"))
        self.assertEqual(sales.cgst_amount, Decimal("9.00"))
        self.assertEqual(sales.sgst_amount, Decimal("9.00"))
        self.assertEqual(purchase.purchase_amount, Decimal("200.00"))
        self.assertEqual(payment.expense_amount, Decimal("50.00"))
        self.assertEqual(payment.total_amount, Decimal("50.00"))
        row = _voucher_row("company-1", payment)
        self.assertEqual(row["total_amount"], row["amount"])
        self.assertEqual(row["date"], row["voucher_date"])

    def test_payment_is_not_assumed_to_be_an_expense(self) -> None:
        payment = parse_daybook_xml(DAYBOOK_XML)[2]
        self.assertEqual(payment.expense_amount, Decimal("0.00"))

    def test_summarizes_by_month_and_excludes_unclassified_payments(self) -> None:
        vouchers = parse_daybook_xml(
            DAYBOOK_XML, expense_ledger_names={"Office Rent"}
        )
        summary = summarize_vouchers(vouchers)[0]
        self.assertEqual(summary["period_start"], "2026-10-01")
        self.assertEqual(summary["period_end"], "2026-10-31")
        self.assertEqual(summary["total_sales"], Decimal("100.00"))
        self.assertEqual(summary["total_purchases"], Decimal("200.00"))
        self.assertEqual(summary["total_expenses"], Decimal("50.00"))
        self.assertEqual(summary["net_profit"], Decimal("-150.00"))
        self.assertEqual(summary["gst_payable"], Decimal("18.00"))
        self.assertEqual(summary["gst_input"], Decimal("36.00"))
        row = _summary_row("company-1", summary, "2026-10-31T12:00:00+00:00")
        self.assertEqual(row["period_date"], "2026-10-01")

    def test_rejects_malformed_or_error_xml(self) -> None:
        with self.assertRaises(SyncError):
            parse_daybook_xml(b"<ENVELOPE>")
        with self.assertRaises(SyncError):
            parse_daybook_xml(b"<ENVELOPE><LINEERROR>Unknown company</LINEERROR></ENVELOPE>")

    def test_uses_stable_fallback_id_when_tally_id_is_missing(self) -> None:
        first = b"""<ENVELOPE><VOUCHER VCHTYPE="Sales">
          <DATE>20261015</DATE><VOUCHERNUMBER>S-002</VOUCHERNUMBER>
          <AMOUNT>100</AMOUNT></VOUCHER></ENVELOPE>"""
        changed = b"""<ENVELOPE><VOUCHER VCHTYPE="Sales">
          <DATE>20261015</DATE><VOUCHERNUMBER>S-002</VOUCHERNUMBER>
          <AMOUNT>125</AMOUNT></VOUCHER></ENVELOPE>"""
        first_id = parse_daybook_xml(first)[0].tally_voucher_id
        changed_id = parse_daybook_xml(changed)[0].tally_voucher_id
        self.assertEqual(first_id, changed_id)
        self.assertTrue(first_id.startswith("fallback-"))

    def test_retries_network_errors(self) -> None:
        request = Request("http://localhost:9000")
        with (
            patch(
                "tally_sync.urllib.request.build_opener"
            ) as urlopen,
            patch("tally_sync.urllib.request.ProxyHandler") as proxy_handler,
            patch("tally_sync._retry_delay") as retry_delay,
        ):
            opener = Mock()
            opener.open.side_effect = [URLError("offline"), BytesIO(b"response")]
            urlopen.return_value = opener
            response = _http_request(request, retries=1, timeout=1)
        self.assertEqual(response, b"response")
        self.assertEqual(opener.open.call_count, 2)
        proxy_handler.assert_called_once_with({})
        retry_delay.assert_called_once_with(0)

    def test_retries_http_429_and_503_with_backoff(self) -> None:
        request = Request("http://localhost:9000")
        with (
            patch("tally_sync.urllib.request.build_opener") as build_opener,
            patch("tally_sync.urllib.request.ProxyHandler") as proxy_handler,
            patch("tally_sync._retry_delay") as retry_delay,
        ):
            opener = Mock()
            opener.open.side_effect = [
                HTTPError(request.full_url, 429, "busy", {}, None),
                HTTPError(request.full_url, 503, "unavailable", {}, None),
                BytesIO(b"response"),
            ]
            build_opener.return_value = opener
            _OPENER_CACHE.pop("http", None)
            self.assertEqual(
                _http_request(request, retries=2, timeout=1),
                b"response",
            )
        self.assertEqual(opener.open.call_count, 3)
        self.assertEqual(retry_delay.call_count, 2)
        proxy_handler.assert_called_once_with({})

    def test_https_requests_use_direct_tls_13_transport(self) -> None:
        request = Request("https://project.example/rest/v1/vouchers")
        with (
            patch("tally_sync.urllib.request.build_opener") as build_opener,
            patch("tally_sync.urllib.request.ProxyHandler") as proxy_handler,
            patch("tally_sync.urllib.request.HTTPSHandler") as https_handler,
        ):
            opener = Mock()
            opener.open.return_value = BytesIO(b"response")
            build_opener.return_value = opener
            self.assertEqual(_http_request(request, retries=0, timeout=1), b"response")

        proxy_handler.assert_called_once_with({})
        context = https_handler.call_args.kwargs["context"]
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_3)
        opener.open.assert_called_once_with(request, timeout=1)

    def test_http_redirects_are_not_followed(self) -> None:
        redirect_handler = _NoRedirectHandler()
        self.assertIsNone(
            redirect_handler.redirect_request(
                Request("https://project.example/rest/v1/vouchers"),
                Mock(),
                307,
                "Temporary Redirect",
                {},
                "https://other.example/rest/v1/vouchers",
            )
        )

    def test_requires_tls_for_remote_supabase(self) -> None:
        self.assertEqual(
            _validate_supabase_url("https://project.example/"),
            "https://project.example",
        )
        self.assertEqual(
            _validate_supabase_url("http://localhost:54321"),
            "http://localhost:54321",
        )
        with self.assertRaises(SyncError):
            _validate_supabase_url("http://localhost.evil.test")

    def test_validates_tally_host(self) -> None:
        self.assertEqual(
            _validate_tally_url("http://127.0.0.1:9000/"),
            "http://127.0.0.1:9000",
        )
        self.assertEqual(
            _validate_tally_url("http://localhost:9000"),
            "http://127.0.0.1:9000",
        )
        for unsafe_url in (
            "http://192.168.1.20:9000",
            "http://127.0.0.1:9001",
            "https://127.0.0.1:9000",
        ):
            with self.subTest(url=unsafe_url), self.assertRaises(SyncError):
                _validate_tally_url(unsafe_url)

    def test_reads_documented_tally_url_setting_with_host_precedence(self) -> None:
        with patch.dict(
            os.environ,
            {"TALLY_URL": "http://localhost:9000"},
            clear=True,
        ):
            self.assertEqual(_tally_url_from_environment(), "http://127.0.0.1:9000")
        with patch.dict(
            os.environ,
            {
                "TALLY_URL": "http://localhost:9000",
                "TALLY_HOST": "http://127.0.0.1:9000",
            },
            clear=True,
        ):
            self.assertEqual(_tally_url_from_environment(), "http://127.0.0.1:9000")

    def test_loads_env_file_without_overriding_existing_environment(self) -> None:
        with TemporaryDirectory() as directory:
            env_path = Path(directory) / ".env"
            env_path.write_text(
                'SUPABASE_URL="https://env.supabase.co"\n'
                "TALLY_COMPANY_NAME=Acme Traders\n",
                encoding="utf-8",
            )
            with patch.dict(
                os.environ,
                {"SUPABASE_URL": "https://existing.supabase.co"},
                clear=True,
            ):
                _load_env_file(env_path)
                self.assertEqual(
                    os.environ["SUPABASE_URL"], "https://existing.supabase.co"
                )
                self.assertEqual(os.environ["TALLY_COMPANY_NAME"], "Acme Traders")

    def test_sync_state_is_read_and_written_as_absolute_iso_date(self) -> None:
        with TemporaryDirectory() as directory:
            state_path = Path(directory) / ".sync_state.json"
            with patch("tally_sync.SYNC_STATE_PATH", state_path):
                self.assertIsNone(_read_sync_state())
                _write_sync_state(date(2026, 10, 31))
                self.assertEqual(
                    _read_sync_state(),
                    date(2026, 10, 31),
                )

    def test_supabase_upsert_uses_bearer_service_role_authorization(self) -> None:
        request_ref = {}

        def capture_request(request: Request, retries: int, timeout: int) -> bytes:
            del retries, timeout
            request_ref["request"] = request
            return b""

        with patch("tally_sync._http_request", side_effect=capture_request):
            _supabase_upsert(
                "https://project.example",
                "service-secret",
                "vouchers",
                "company_id,tally_voucher_id",
                [{"company_id": "company"}],
                retries=0,
                timeout=1,
            )

        request = request_ref["request"]
        authorization = request.get_header("Authorization")
        self.assertEqual(authorization, "Bearer service-secret")

    def test_supabase_upsert_splits_rows_into_configured_batches(self) -> None:
        payload_sizes = []

        def capture_request(request: Request, retries: int, timeout: int) -> bytes:
            del retries, timeout
            payload_sizes.append(len(json.loads(request.data or b"[]")))
            return b""

        with (
            patch("tally_sync.UPSERT_BATCH_SIZE", 2),
            patch("tally_sync._http_request", side_effect=capture_request),
        ):
            _supabase_upsert(
                "https://project.example",
                "service-secret",
                "vouchers",
                "company_id,tally_voucher_id",
                [{"id": str(index)} for index in range(5)],
                retries=0,
                timeout=1,
            )

        self.assertEqual(payload_sizes, [2, 2, 1])

    def test_company_id_supports_legacy_target_name(self) -> None:
        with patch.dict(
            os.environ,
            {"TARGET_COMPANY_ID": "target-id"},
            clear=True,
        ):
            self.assertEqual(_company_id_from_environment(), "target-id")

    def test_company_id_prefers_current_name_when_both_are_set(self) -> None:
        with patch.dict(
            os.environ,
            {
                "TALLY_COMPANY_ID": "tally-id",
                "TARGET_COMPANY_ID": "target-id",
            },
            clear=True,
        ):
            self.assertEqual(_company_id_from_environment(), "tally-id")

    def test_company_id_requires_either_supported_environment_variable(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(SyncError, "TALLY_COMPANY_ID"):
                _company_id_from_environment()

    def test_main_reports_success_through_structured_logging(self) -> None:
        with patch("tally_sync.run_sync", return_value=(2, 1)):
            with self.assertLogs("tally_sync", level="INFO") as logs:
                self.assertEqual(main(["--once"]), 0)
        self.assertEqual(logs.records[-1].levelname, "SUCCESS")
        self.assertIn("Tally sync complete", logs.records[-1].getMessage())

    def test_main_reports_sync_errors_through_structured_logging(self) -> None:
        with patch("tally_sync.run_sync", side_effect=SyncError("missing config")):
            with self.assertLogs("tally_sync", level="ERROR") as logs:
                self.assertEqual(main(["--once"]), 1)
        self.assertEqual(logs.records[-1].levelname, "ERROR")
        self.assertIn("Tally sync failed: missing config", logs.records[-1].getMessage())

    def test_daemon_runs_periodic_sync_then_final_shutdown_flush(self) -> None:
        stop_event = Mock()
        stop_event.is_set.return_value = False
        stop_event.wait.return_value = True
        with (
            patch("tally_sync.threading.Event", return_value=stop_event),
            patch("tally_sync.signal.signal"),
            patch("tally_sync.atexit.register"),
            patch("tally_sync.atexit.unregister"),
            patch("tally_sync.run_sync", return_value=(1, 1)) as sync,
        ):
            self.assertEqual(run_daemon(interval_seconds=1800), 0)
        self.assertEqual(sync.call_count, 2)
        stop_event.wait.assert_called_once_with(300)

    def test_resolve_sync_window_supports_repeated_same_day_polls(self) -> None:
        today = date(2026, 12, 13)
        with patch.dict(os.environ, {}, clear=True):
            with patch("tally_sync._read_sync_state", return_value=None):
                self.assertEqual(
                    _resolve_sync_window(today),
                    (date(2026, 4, 1), date(2026, 12, 13), True),
                )
            with patch("tally_sync._read_sync_state", return_value=today):
                self.assertEqual(
                    _resolve_sync_window(today),
                    (date(2026, 12, 12), date(2026, 12, 13), True),
                )
            april_first = date(2026, 4, 1)
            with patch("tally_sync._read_sync_state", return_value=april_first):
                self.assertEqual(
                    _resolve_sync_window(april_first),
                    (april_first, april_first, True),
                )

    def test_resolve_sync_window_manual_override_skips_state_persistence(self) -> None:
        today = date(2026, 12, 13)
        with patch.dict(
            os.environ,
            {"TALLY_SYNC_FROM_DATE": "2026-10-01", "TALLY_SYNC_TO_DATE": "2026-10-31"},
            clear=True,
        ):
            self.assertEqual(
                _resolve_sync_window(today),
                (date(2026, 10, 1), date(2026, 10, 31), False),
            )
        with patch.dict(
            os.environ,
            {"TALLY_SYNC_FROM_DATE": "2026-11-01", "TALLY_SYNC_TO_DATE": "2026-10-31"},
            clear=True,
        ):
            with self.assertRaisesRegex(SyncError, "must not be after"):
                _resolve_sync_window(today)

    def test_rejects_xml_with_doctype_or_entity_declarations(self) -> None:
        class ChunkedBytesIO:
            def __init__(self, data: bytes, chunk_size: int = 4) -> None:
                self._data = data
                self._chunk_size = chunk_size
                self._offset = 0

            def read(self, size: int = -1) -> bytes:
                limit = self._chunk_size if size < 0 else min(size, self._chunk_size)
                chunk = self._data[self._offset : self._offset + limit]
                self._offset += len(chunk)
                return chunk

        doctype_xml = b'<?xml version="1.0"?><!DOCTYPE foo><ENVELOPE></ENVELOPE>'
        entity_xml = b'<?xml version="1.0"?><!ENTITY x "boom"><ENVELOPE></ENVELOPE>'
        with self.assertRaisesRegex(SyncError, "DTD or entity"):
            parse_daybook_xml(doctype_xml)
        with self.assertRaisesRegex(SyncError, "DTD or entity"):
            parse_daybook_xml_stream(ChunkedBytesIO(entity_xml))

    def test_start_sync_run_treats_http_409_insert_as_active_conflict(self) -> None:
        captured_headers: list[dict[str, str]] = []

        def fake_request(request: Request, retries: int, timeout: int) -> bytes:
            del retries, timeout
            if request.get_method() == "GET":
                return b"[]"
            if request.get_method() == "POST":
                captured_headers.append(dict(request.header_items()))
                raise SyncError("Remote service returned HTTP 409.")
            return b""

        with patch("tally_sync._http_request", side_effect=fake_request):
            with self.assertRaisesRegex(SyncError, "Another sync run is already active"):
                _start_sync_run(
                    "https://project.example",
                    "service-key",
                    "company-1",
                    "worker-1",
                    0,
                    1,
                )
        self.assertEqual(len(captured_headers), 1)
        self.assertEqual(captured_headers[0].get("Prefer"), "return=representation")


if __name__ == "__main__":
    unittest.main()
