#!/usr/bin/env python3
"""Synchronize TallyPrime Day Book vouchers with Supabase.

The standard-library worker streams XML, deduplicates by tenant and Tally ID,
and upserts voucher batches and monthly summaries. Run ``python tally_sync.py
--once`` for a single pass or omit ``--once`` for the adaptive daemon. Local
configuration is read from the adjacent, git-ignored ``.env`` file.
"""

from __future__ import annotations

import argparse
import atexit
import gzip
import hashlib
import io
import json
import logging
import os
import random
import re
import signal
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, BinaryIO


TALLY_URL = "http://127.0.0.1:9000"
SYNC_INTERVAL_SECONDS = 30 * 60
CENT = Decimal("0.01")
MAX_RESPONSE_BYTES = 50 * 1024 * 1024
UPSERT_BATCH_SIZE = 250
TAX_LEDGER_TOKENS = {
    "cgst": ("cgst",),
    "sgst": ("sgst",),
    "igst": ("igst",),
}
SUCCESS_LEVEL = logging.INFO + 5
logging.addLevelName(SUCCESS_LEVEL, "SUCCESS")
logger = logging.getLogger(__name__)
SYNC_STATE_PATH = Path(__file__).with_name(".sync_state.json")


class SyncError(Exception):
    """An expected configuration, transport, or data error during synchronization."""


@dataclass(frozen=True)
class Voucher:
    tally_voucher_id: str
    voucher_number: str | None
    voucher_type: str
    voucher_date: date
    party_name: str | None
    narration: str | None
    total_amount: Decimal
    sales_amount: Decimal
    purchase_amount: Decimal
    expense_amount: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    raw_ledger_entries: list[dict[str, str]]


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].upper()


def _child_text(element: ET.Element, *names: str) -> str | None:
    expected = {name.upper() for name in names}
    for child in element.iter():
        if child is element or _local_name(child.tag) not in expected:
            continue
        if child.text and child.text.strip():
            return child.text.strip()
    return None


def _attribute(element: ET.Element, *names: str) -> str | None:
    expected = {name.upper() for name in names}
    for key, value in element.attrib.items():
        if key.upper() in expected and value.strip():
            return value.strip()
    return None


def _decimal(value: str | None) -> Decimal:
    if not value:
        return Decimal("0")
    text = value.strip().replace(",", "")
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    text = re.sub(r"[^0-9.\-]", "", text)
    if not text or text in {"-", ".", "-."}:
        return Decimal("0")
    try:
        result = Decimal(text)
    except InvalidOperation as error:
        raise SyncError("Tally returned an invalid monetary amount.") from error
    return -result if negative else result


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _parse_date(value: str | None) -> date:
    if not value:
        raise SyncError("A Tally voucher is missing its date.")
    for pattern in ("%Y%m%d", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value[:10], pattern).date()
        except ValueError:
            continue
    raise SyncError("Tally returned a voucher date in an unsupported format.")


def _normalize_voucher_type(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.strip().casefold()
    aliases = {
        "sales": ("sales", "sale"),
        "purchase": ("purchase", "purchases"),
        "receipt": ("receipt", "receipts"),
        "payment": ("payment", "payments"),
    }
    for voucher_type, names in aliases.items():
        if any(
            normalized == name or normalized.startswith(f"{name} ")
            for name in names
        ):
            return voucher_type
    return None


def build_daybook_request(
    company_name: str, from_date: date, to_date: date
) -> bytes:
    envelope = ET.Element("ENVELOPE")
    header = ET.SubElement(envelope, "HEADER")
    ET.SubElement(header, "TALLYREQUEST").text = "Export Data"
    body = ET.SubElement(envelope, "BODY")
    export_data = ET.SubElement(body, "EXPORTDATA")
    request_description = ET.SubElement(export_data, "REQUESTDESC")
    ET.SubElement(request_description, "REPORTNAME").text = "Day Book"
    variables = ET.SubElement(request_description, "STATICVARIABLES")
    ET.SubElement(variables, "SVEXPORTFORMAT").text = "$$SysName:XML"
    ET.SubElement(variables, "SVFROMDATE").text = from_date.strftime("%Y%m%d")
    ET.SubElement(variables, "SVTODATE").text = to_date.strftime("%Y%m%d")
    ET.SubElement(variables, "SVCURRENTCOMPANY").text = company_name
    return ET.tostring(envelope, encoding="utf-8", xml_declaration=True)


def _ledger_entries(voucher_element: ET.Element) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    for entry in voucher_element.iter():
        if not _local_name(entry.tag).endswith("LEDGERENTRIES.LIST"):
            continue
        ledger_name = _child_text(entry, "LEDGERNAME")
        amount = _child_text(entry, "AMOUNT")
        if not ledger_name or amount is None:
            continue
        entries.append({"ledger_name": ledger_name, "amount": amount})
    return entries


def _tax_amounts(entries: list[dict[str, str]]) -> dict[str, Decimal]:
    totals = {name: Decimal("0") for name in TAX_LEDGER_TOKENS}
    for entry in entries:
        ledger_name = entry["ledger_name"].casefold()
        for tax_name, tokens in TAX_LEDGER_TOKENS.items():
            if any(token in ledger_name for token in tokens):
                totals[tax_name] += abs(_decimal(entry["amount"]))
                break
    return {name: _money(amount) for name, amount in totals.items()}


def parse_daybook_xml(
    xml_bytes: bytes, expense_ledger_names: set[str] | None = None
) -> list[Voucher]:
    return parse_daybook_xml_stream(
        io.BytesIO(xml_bytes),
        expense_ledger_names=expense_ledger_names,
    )


def parse_daybook_xml_stream(
    xml_stream: BinaryIO,
    expense_ledger_names: set[str] | None = None,
) -> list[Voucher]:
    """Stream a Tally XML export in constant memory while preserving O(N) deduplication."""
    try:
        parser = ET.iterparse(xml_stream, events=("end",))
    except (ET.ParseError, OSError) as error:
        raise SyncError("Tally returned malformed or unreadable XML.") from error

    configured_expenses = {
        name.strip().casefold()
        for name in expense_ledger_names or set()
        if name.strip()
    }
    vouchers: dict[str, Voucher] = {}
    try:
        for _, element in parser:
            local_name = _local_name(element.tag)
            if local_name == "LINEERROR" and element.text and element.text.strip():
                raise SyncError(
                    f"Tally rejected the Day Book request: {element.text.strip()}"
                )
            if local_name == "STATUS" and element.text and element.text.strip() == "0":
                raise SyncError("Tally reported an unsuccessful Day Book export.")
            if local_name == "VOUCHER":
                voucher_type = _normalize_voucher_type(
                    _attribute(element, "VCHTYPE", "VOUCHERTYPENAME")
                    or _child_text(element, "VOUCHERTYPENAME")
                )
                if voucher_type is not None:
                    voucher_date = _parse_date(_child_text(element, "DATE"))
                    raw_entries = _ledger_entries(element)
                    taxes = _tax_amounts(raw_entries)
                    tax_total = sum(taxes.values(), Decimal("0"))
                    voucher_amount = _child_text(element, "AMOUNT")
                    if voucher_amount is not None:
                        total_amount = abs(_decimal(voucher_amount))
                    else:
                        total_amount = sum(
                            (abs(_decimal(entry["amount"])) for entry in raw_entries),
                            Decimal("0"),
                        ) / 2
                    total_amount = _money(total_amount)

                    sales_amount = Decimal("0")
                    purchase_amount = Decimal("0")
                    expense_amount = Decimal("0")
                    if voucher_type == "sales":
                        sales_amount = _money(max(total_amount - tax_total, Decimal("0")))
                    elif voucher_type == "purchase":
                        purchase_amount = _money(max(total_amount - tax_total, Decimal("0")))
                    elif voucher_type == "payment" and configured_expenses:
                        expense_amount = _money(
                            sum(
                                (
                                    abs(_decimal(entry["amount"]))
                                    for entry in raw_entries
                                    if entry["ledger_name"].casefold()
                                    in configured_expenses
                                ),
                                Decimal("0"),
                            )
                        )

                    voucher_number = _child_text(element, "VOUCHERNUMBER")
                    stable_id = (
                        _child_text(element, "MASTERID", "GUID", "REMOTEID")
                        or _attribute(element, "GUID", "REMOTEID")
                    )
                    if stable_id:
                        voucher_id = stable_id
                    elif voucher_number:
                        fallback_identity = (
                            f"{voucher_date.isoformat()}|{voucher_type}|"
                            f"{voucher_number}"
                        )
                        voucher_id = "fallback-" + hashlib.sha256(
                            fallback_identity.encode("utf-8")
                        ).hexdigest()
                    else:
                        raise SyncError(
                            "A Tally voucher has neither a stable ID nor "
                            "a voucher number."
                        )

                    vouchers[voucher_id] = Voucher(
                        tally_voucher_id=voucher_id,
                        voucher_number=voucher_number,
                        voucher_type=voucher_type,
                        voucher_date=voucher_date,
                        party_name=_child_text(
                            element, "PARTYLEDGERNAME", "PARTYNAME"
                        ),
                        narration=_child_text(element, "NARRATION"),
                        total_amount=total_amount,
                        sales_amount=sales_amount,
                        purchase_amount=purchase_amount,
                        expense_amount=expense_amount,
                        cgst_amount=taxes["cgst"],
                        sgst_amount=taxes["sgst"],
                        igst_amount=taxes["igst"],
                        raw_ledger_entries=raw_entries,
                    )
            if local_name == "VOUCHER":
                element.clear()
    except ET.ParseError as error:
        raise SyncError("Tally returned malformed XML.") from error
    return list(vouchers.values())


def summarize_vouchers(vouchers: list[Voucher]) -> list[dict[str, Any]]:
    groups: dict[date, list[Voucher]] = defaultdict(list)
    for voucher in vouchers:
        period_start = voucher.voucher_date.replace(day=1)
        groups[period_start].append(voucher)

    summaries: list[dict[str, Any]] = []
    for period_start, period_vouchers in sorted(groups.items()):
        next_month = (
            period_start.replace(year=period_start.year + 1, month=1)
            if period_start.month == 12
            else period_start.replace(month=period_start.month + 1)
        )
        period_end = next_month - timedelta(days=1)
        sales = sum(
            (item.sales_amount for item in period_vouchers), Decimal("0")
        )
        purchases = sum(
            (item.purchase_amount for item in period_vouchers), Decimal("0")
        )
        expenses = sum(
            (item.expense_amount for item in period_vouchers), Decimal("0")
        )
        gst_payable = sum(
            (
                item.cgst_amount + item.sgst_amount + item.igst_amount
                for item in period_vouchers
                if item.voucher_type == "sales"
            ),
            Decimal("0"),
        )
        gst_input = sum(
            (
                item.cgst_amount + item.sgst_amount + item.igst_amount
                for item in period_vouchers
                if item.voucher_type == "purchase"
            ),
            Decimal("0"),
        )
        summaries.append(
            {
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
                "total_sales": _money(sales),
                "total_purchases": _money(purchases),
                "total_expenses": _money(expenses),
                "net_profit": _money(sales - purchases - expenses),
                "gst_payable": _money(gst_payable),
                "gst_input": _money(gst_input),
            }
        )
    return summaries


def _deduplicate_vouchers(
    company_id: str, vouchers: list[Voucher]
) -> list[Voucher]:
    """Return at most one voucher per (company_id, tally_voucher_id)."""
    deduplicated: dict[tuple[str, str], Voucher] = {}
    for voucher in vouchers:
        key = (company_id, voucher.tally_voucher_id)
        deduplicated[key] = voucher
    return list(deduplicated.values())


def _deduplicate_voucher_rows(
    company_id: str, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    deduplicated: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        row_company_id = str(row.get("company_id") or company_id)
        tally_id = str(row.get("tally_voucher_id", "")).strip()
        if not tally_id:
            continue
        deduplicated[(row_company_id, tally_id)] = row
    return list(deduplicated.values())


def _batch_payload_hash(vouchers: list[dict[str, Any]]) -> str:
    volatile_fields = {"id", "created_at", "updated_at"}
    canonical_rows: list[str] = []
    for voucher in vouchers:
        canonical_row = {
            key: value
            for key, value in voucher.items()
            if key not in volatile_fields
        }
        canonical_rows.append(
            json.dumps(
                canonical_row,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        )
    canonical = json.dumps(
        sorted(canonical_rows),
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _retry_delay(attempt: int) -> None:
    base = 0.5
    delay = base * (2**attempt) + random.uniform(0, 0.5)
    time.sleep(min(delay, 30))


def _adaptive_poll_interval(vouchers_processed: int, idle_interval: int) -> int:
    return 300 if vouchers_processed > 0 else idle_interval


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        _ = (req, fp, code, msg, headers, newurl)
        return None


_OPENER_CACHE: dict[str, urllib.request.OpenerDirector] = {}
_OPENER_CACHE_LOCK = threading.Lock()


def _http_request(
    request: urllib.request.Request, retries: int, timeout: int
) -> bytes:
    transport = "https" if request.full_url.startswith("https://") else "http"
    with _OPENER_CACHE_LOCK:
        opener = _OPENER_CACHE.get(transport)
        if opener is None:
            handlers: list[Any] = [
                urllib.request.ProxyHandler({}),
                _NoRedirectHandler(),
            ]
            if transport == "https":
                tls_context = ssl.create_default_context()
                tls_context.minimum_version = ssl.TLSVersion.TLSv1_3
                handlers.append(
                    urllib.request.HTTPSHandler(context=tls_context)
                )
            opener = urllib.request.build_opener(*handlers)
            if not hasattr(opener, "_mock_name"):
                _OPENER_CACHE[transport] = opener

    for attempt in range(retries + 1):
        try:
            with opener.open(request, timeout=timeout) as response:
                body = response.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise SyncError("The Tally response exceeded the 50 MB limit.")
                return body
        except urllib.error.HTTPError as error:
            if error.code in {429, 502, 503, 504}:
                if attempt < retries:
                    _retry_delay(attempt)
                    continue
            raise SyncError(
                f"Remote service returned HTTP {error.code}."
            ) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            if attempt < retries:
                _retry_delay(attempt)
                continue
            raise SyncError("Unable to reach a configured remote service.") from error
    raise SyncError("Remote service retry limit was reached.")


def fetch_tally_daybook(
    company_name: str,
    from_date: date,
    to_date: date,
    retries: int,
    timeout: int,
    tally_url: str = TALLY_URL,
) -> bytes:
    request = urllib.request.Request(
        tally_url,
        data=build_daybook_request(company_name, from_date, to_date),
        headers={"Content-Type": "application/xml; charset=utf-8"},
        method="POST",
    )
    return _http_request(request, retries, timeout)


def _supabase_upsert(
    supabase_url: str,
    service_key: str,
    table: str,
    conflict_columns: str,
    rows: list[dict[str, Any]],
    retries: int,
    timeout: int,
) -> int:
    if not rows:
        return 0
    encoded_conflict = urllib.parse.quote(conflict_columns, safe="")
    url = f"{supabase_url.rstrip('/')}/rest/v1/{table}?on_conflict={encoded_conflict}"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    compressed_bytes = 0
    for offset in range(0, len(rows), UPSERT_BATCH_SIZE):
        payload = json.dumps(
            rows[offset : offset + UPSERT_BATCH_SIZE],
            separators=(",", ":"),
        ).encode("utf-8")
        if len(payload) > 2048:
            compressed = gzip.compress(payload, compresslevel=6)
            ratio = int((1 - len(compressed) / len(payload)) * 100)
            logger.info(
                "[INFO] Compressed payload %d%% (%d -> %d bytes)",
                ratio,
                len(payload),
                len(compressed),
            )
            payload = compressed
            compressed_bytes += len(compressed)
            headers["Content-Encoding"] = "gzip"
        else:
            headers.pop("Content-Encoding", None)
        request = urllib.request.Request(
            url, data=payload, headers=headers, method="POST"
        )
        _http_request(request, retries, timeout)
    return compressed_bytes


def _supabase_delete_missing_vouchers(
    supabase_url: str,
    service_key: str,
    company_id: str,
    from_date: date,
    to_date: date,
    current_voucher_ids: set[str],
    retries: int,
    timeout: int,
) -> int:
    query = urllib.parse.urlencode(
        {
            "select": "tally_voucher_id",
            "company_id": f"eq.{company_id}",
            "voucher_date": f"gte.{from_date.isoformat()}",
            "limit": "10000",
        }
    )
    # PostgREST accepts only a single comparison for each range parameter.
    query += f"&voucher_date=lte.{to_date.isoformat()}"
    request = urllib.request.Request(
        f"{supabase_url.rstrip('/')}/rest/v1/vouchers?{query}",
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Accept": "application/json",
        },
        method="GET",
    )
    response = _http_request(request, retries, timeout)
    existing_rows = json.loads(response.decode("utf-8")) if response else []
    if not isinstance(existing_rows, list):
        raise SyncError("Unable to verify vouchers removed from Tally.")

    missing_ids = sorted(
        {
            str(row["tally_voucher_id"]).strip()
            for row in existing_rows
            if isinstance(row, dict)
            and str(row.get("tally_voucher_id") or "").strip()
            not in current_voucher_ids
        }
    )
    deleted = 0
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    for tally_id in missing_ids:
        delete_query = urllib.parse.urlencode(
            {
                "company_id": f"eq.{company_id}",
                "tally_voucher_id": f"eq.{tally_id}",
            }
        )
        delete_request = urllib.request.Request(
            f"{supabase_url.rstrip('/')}/rest/v1/vouchers?{delete_query}",
            headers=headers,
            method="DELETE",
        )
        _http_request(delete_request, retries, timeout)
        deleted += 1
    return deleted


def _voucher_row(company_id: str, voucher: Voucher) -> dict[str, Any]:
    return {
        "company_id": company_id,
        "tally_voucher_id": voucher.tally_voucher_id,
        "voucher_number": voucher.voucher_number,
        "voucher_type": voucher.voucher_type,
        "date": voucher.voucher_date.isoformat(),
        "voucher_date": voucher.voucher_date.isoformat(),
        "party_name": voucher.party_name,
        "narration": voucher.narration,
        "total_amount": str(voucher.total_amount),
        "amount": str(voucher.total_amount),
        "sales_amount": str(voucher.sales_amount),
        "purchase_amount": str(voucher.purchase_amount),
        "expense_amount": str(voucher.expense_amount),
        "cgst_amount": str(voucher.cgst_amount),
        "sgst_amount": str(voucher.sgst_amount),
        "igst_amount": str(voucher.igst_amount),
        "raw_ledger_entries": voucher.raw_ledger_entries,
        "updated_at": datetime.now().astimezone().isoformat(),
    }


def _summary_row(
    company_id: str, summary: dict[str, Any], synced_at: str
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "company_id": company_id,
        "period_date": summary["period_start"],
        "period_start": summary["period_start"],
        "period_end": summary["period_end"],
        "last_synced_at": synced_at,
        "updated_at": synced_at,
    }
    for field in (
        "total_sales",
        "total_purchases",
        "total_expenses",
        "net_profit",
        "gst_payable",
        "gst_input",
    ):
        row[field] = str(summary[field])
    return row


def _sync_worker_id() -> str:
    configured = os.environ.get("FINORA_WORKER_ID", "").strip()
    if configured:
        return configured
    hostname = (
        os.environ.get("COMPUTERNAME")
        or os.environ.get("HOSTNAME")
        or "tally-worker"
    ).strip()
    return f"{hostname}:{uuid.uuid4()}"


def _start_sync_run(
    supabase_url: str,
    service_key: str,
    company_id: str,
    worker_id: str,
    retries: int,
    timeout: int,
) -> str | None:
    stale_before = (datetime.now().astimezone() - timedelta(minutes=15)).isoformat()
    stale_request = urllib.request.Request(
        f"{supabase_url}/rest/v1/sync_runs"
        f"?company_id=eq.{urllib.parse.quote(company_id)}"
        "&status=eq.running"
        "&started_at=lt."
        f"{urllib.parse.quote(stale_before, safe='')}",
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        },
        method="PATCH",
        data=json.dumps(
            {
                "status": "failed",
                "error_message": "Sync run exceeded the 15-minute stale threshold.",
                "completed_at": datetime.now().astimezone().isoformat(),
            },
            separators=(",", ":"),
        ).encode("utf-8"),
    )
    try:
        _http_request(stale_request, retries, timeout)
    except SyncError:
        logger.warning("Unable to expire stale sync telemetry; continuing.")

    active_request = urllib.request.Request(
        f"{supabase_url}/rest/v1/sync_runs"
        f"?select=id&company_id=eq.{urllib.parse.quote(company_id)}"
        "&status=eq.running&limit=1",
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        active_response = _http_request(active_request, retries, timeout)
        active_rows = json.loads(active_response.decode("utf-8")) if active_response else []
        if isinstance(active_rows, list) and active_rows:
            raise SyncError(
                "Another sync run is already active for this company."
            )
    except json.JSONDecodeError as error:
        raise SyncError("Unable to verify active sync telemetry.") from error

    payload = json.dumps(
        {
            "company_id": company_id,
            "worker_id": worker_id,
            "status": "running",
            "vouchers_processed": 0,
            "duration_ms": 0,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    request = urllib.request.Request(
        f"{supabase_url}/rest/v1/sync_runs",
        data=payload,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=representation",
        },
        method="POST",
    )
    try:
        response = _http_request(request, retries, timeout)
        rows = json.loads(response.decode("utf-8")) if response else []
        if isinstance(rows, list) and rows:
            return str(rows[0].get("id")) if rows[0].get("id") else None
    except SyncError as error:
        if "HTTP 409" in str(error) or "23505" in str(error):
            raise SyncError(
                "Another sync run is already active for this company."
            ) from error
        logger.warning(
            "Sync telemetry unavailable; continuing without sync_runs."
        )
    except json.JSONDecodeError:
        logger.warning(
            "Sync telemetry unavailable; continuing without sync_runs."
        )
    return None


def _complete_sync_run(
    supabase_url: str,
    service_key: str,
    sync_run_id: str | None,
    *,
    status: str,
    vouchers_processed: int,
    duration_ms: int,
    error_message: str | None,
    payload_hash: str = "",
    compressed_bytes: int = 0,
    retries: int,
    timeout: int,
) -> None:
    if not sync_run_id:
        return
    payload = json.dumps(
        {
            "status": status,
            "vouchers_processed": vouchers_processed,
            "duration_ms": max(duration_ms, 0),
            "payload_hash": payload_hash,
            "compressed_bytes": max(compressed_bytes, 0),
            "error_message": error_message,
            "completed_at": datetime.now().astimezone().isoformat(),
        },
        separators=(",", ":"),
    ).encode("utf-8")
    request = urllib.request.Request(
        f"{supabase_url}/rest/v1/sync_runs?id=eq.{urllib.parse.quote(sync_run_id)}",
        data=payload,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        },
        method="PATCH",
    )
    try:
        _http_request(request, retries, timeout)
    except SyncError:
        logger.warning(
            "Unable to complete sync telemetry run %s.",
            sync_run_id,
        )


def _date_from_environment(name: str, fallback: date) -> date:
    value = os.environ.get(name)
    if not value:
        return fallback
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise SyncError(f"{name} must use YYYY-MM-DD format.") from error


def _read_sync_state() -> date | None:
    if not SYNC_STATE_PATH.exists():
        return None
    try:
        state = json.loads(SYNC_STATE_PATH.read_text(encoding="utf-8"))
        value = state.get("last_successful_sync_date")
        return date.fromisoformat(value) if isinstance(value, str) else None
    except (OSError, json.JSONDecodeError, ValueError):
        logger.warning(
            "Ignoring unreadable sync state at %s.",
            SYNC_STATE_PATH,
        )
        return None


def _write_sync_state(sync_date: date) -> None:
    try:
        SYNC_STATE_PATH.write_text(
            json.dumps(
                {"last_successful_sync_date": sync_date.isoformat()},
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
    except OSError as error:
        logger.warning("Unable to persist sync state: %s", error)


def _required_environment(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SyncError(f"Required environment variable {name} is missing.")
    return value


def _company_id_from_environment() -> str:
    company_id = (
        os.environ.get("TALLY_COMPANY_ID", "").strip()
        or os.environ.get("TARGET_COMPANY_ID", "").strip()
    )
    if not company_id:
        raise SyncError(
            "Required environment variable TALLY_COMPANY_ID "
            "(or TARGET_COMPANY_ID) is missing."
        )
    return company_id


def _validate_supabase_url(value: str) -> str:
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme == "https" and parsed.hostname and not parsed.username:
        return value.rstrip("/")
    if parsed.scheme == "http" and parsed.hostname in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        return value.rstrip("/")
    raise SyncError(
        "SUPABASE_URL must use HTTPS, except for a local development endpoint."
    )


def _validate_tally_url(value: str) -> str:
    try:
        parsed = urllib.parse.urlsplit(value)
        port = parsed.port
    except ValueError as error:
        raise SyncError("TALLY_HOST must be exactly http://127.0.0.1:9000.") from error
    if (
        parsed.scheme == "http"
        and parsed.hostname in {"127.0.0.1", "localhost"}
        and port == 9000
        and not parsed.username
        and not parsed.password
        and parsed.path in {"", "/"}
        and not parsed.query
        and not parsed.fragment
    ):
        return TALLY_URL
    raise SyncError("TALLY_HOST must be exactly http://127.0.0.1:9000.")


def _tally_url_from_environment() -> str:
    value = (
        os.environ.get("TALLY_HOST")
        or os.environ.get("TALLY_URL")
        or TALLY_URL
    )
    return _validate_tally_url(value.strip())


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as error:
        raise SyncError("Unable to read the local .env configuration file.") from error

    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in stripped:
            raise SyncError(f"Invalid .env entry on line {line_number}.")
        name, value = stripped.split("=", 1)
        name = name.strip()
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise SyncError(f"Invalid .env variable name on line {line_number}.")
        if value.startswith(("'", '"')) or value.endswith(("'", '"')):
            if len(value) < 2 or value[0] != value[-1] or value[0] not in {"'", '"'}:
                raise SyncError(f"Unmatched quotes in .env entry on line {line_number}.")
            value = value[1:-1]
        os.environ.setdefault(name, value)


def validate_configuration() -> None:
    _load_env_file(Path(__file__).with_name(".env"))
    supabase_url_setting = (
        os.environ.get("SUPABASE_URL")
        or os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
        or ""
    ).strip()
    if not supabase_url_setting:
        raise SyncError("Required environment variable SUPABASE_URL is missing.")
    _validate_supabase_url(supabase_url_setting)
    _tally_url_from_environment()
    _required_environment("SUPABASE_SERVICE_ROLE_KEY")
    company_id = _company_id_from_environment()
    try:
        str(uuid.UUID(company_id))
    except ValueError as error:
        raise SyncError(
            "TALLY_COMPANY_ID or TARGET_COMPANY_ID must be a valid company UUID."
        ) from error
    _required_environment("TALLY_COMPANY_NAME")


def run_sync() -> tuple[int, int]:
    _load_env_file(Path(__file__).with_name(".env"))
    supabase_url_setting = (
        os.environ.get("SUPABASE_URL")
        or os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
        or ""
    ).strip()
    if not supabase_url_setting:
        raise SyncError("Required environment variable SUPABASE_URL is missing.")
    supabase_url = _validate_supabase_url(supabase_url_setting)
    tally_url = _tally_url_from_environment()
    service_key = _required_environment("SUPABASE_SERVICE_ROLE_KEY")
    company_id = _company_id_from_environment()
    try:
        company_id = str(uuid.UUID(company_id))
    except ValueError as error:
        raise SyncError(
            "TALLY_COMPANY_ID or TARGET_COMPANY_ID must be a valid company UUID."
        ) from error
    company_name = _required_environment("TALLY_COMPANY_NAME")

    today = date.today()
    fiscal_year_start = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
    if os.environ.get("TALLY_SYNC_FROM_DATE"):
        from_date = _date_from_environment("TALLY_SYNC_FROM_DATE", fiscal_year_start)
    else:
        state_date = _read_sync_state()
        from_date = (
            state_date + timedelta(days=1)
            if state_date is not None
            else fiscal_year_start
        )
        from_date = max(from_date, fiscal_year_start)
    to_date = _date_from_environment("TALLY_SYNC_TO_DATE", today)
    if from_date > to_date:
        raise SyncError("TALLY_SYNC_FROM_DATE must not be after TALLY_SYNC_TO_DATE.")

    try:
        retries = int(os.environ.get("TALLY_SYNC_RETRIES", "3"))
        timeout = int(os.environ.get("TALLY_SYNC_TIMEOUT", "30"))
    except ValueError as error:
        raise SyncError("Retry count and timeout must be whole numbers.") from error
    if not 0 <= retries <= 10 or not 1 <= timeout <= 300:
        raise SyncError("Retry count must be 0–10 and timeout must be 1–300 seconds.")

    expenses = {
        name.strip()
        for name in os.environ.get("TALLY_EXPENSE_LEDGER_NAMES", "").split(",")
        if name.strip()
    }
    worker_id = _sync_worker_id()
    started_monotonic = time.perf_counter()
    sync_run_id = _start_sync_run(
        supabase_url,
        service_key,
        company_id,
        worker_id,
        retries,
        timeout,
    )

    try:
        logger.info("Connecting to Tally XML Server at %s...", tally_url)
        tally_xml = fetch_tally_daybook(
            company_name, from_date, to_date, retries, timeout, tally_url
        )
        vouchers = _deduplicate_vouchers(
            company_id, parse_daybook_xml(tally_xml, expenses)
        )
        summaries = summarize_vouchers(vouchers)
        logger.info(
            "Extracted %d vouchers and %d monthly summaries.",
            len(vouchers),
            len(summaries),
        )
        synced_at = datetime.now().astimezone().isoformat()

        voucher_rows = [
            _voucher_row(company_id, voucher) for voucher in vouchers
        ]
        voucher_rows = _deduplicate_voucher_rows(company_id, voucher_rows)
        payload_hash = _batch_payload_hash(voucher_rows)
        compressed_bytes = _supabase_upsert(
            supabase_url,
            service_key,
            "vouchers",
            "company_id,tally_voucher_id",
            voucher_rows,
            retries,
            timeout,
        )
        deleted_voucher_count = _supabase_delete_missing_vouchers(
            supabase_url,
            service_key,
            company_id,
            from_date,
            to_date,
            {voucher["tally_voucher_id"] for voucher in voucher_rows},
            retries,
            timeout,
        )
        if deleted_voucher_count:
            logger.info(
                "Removed %d vouchers no longer present in the Tally export.",
                deleted_voucher_count,
            )
        summary_rows = [
            _summary_row(company_id, summary, synced_at)
            for summary in summaries
        ]
        compressed_bytes += _supabase_upsert(
            supabase_url,
            service_key,
            "financial_summaries",
            "company_id,period_start",
            summary_rows,
            retries,
            timeout,
        )
        _write_sync_state(today)
        duration_ms = int((time.perf_counter() - started_monotonic) * 1000)
        _complete_sync_run(
            supabase_url,
            service_key,
            sync_run_id,
            status="success",
            vouchers_processed=len(voucher_rows),
            duration_ms=duration_ms,
            error_message=None,
            payload_hash=payload_hash,
            compressed_bytes=compressed_bytes,
            retries=retries,
            timeout=timeout,
        )
        return len(voucher_rows), len(summary_rows)
    except Exception as error:
        duration_ms = int((time.perf_counter() - started_monotonic) * 1000)
        _complete_sync_run(
            supabase_url,
            service_key,
            sync_run_id,
            status="failed",
            vouchers_processed=0,
            duration_ms=duration_ms,
            error_message=(
                str(error) if isinstance(error, SyncError)
                else "The sync worker encountered an unexpected error."
            ),
            retries=retries,
            timeout=timeout,
        )
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Synchronize TallyPrime data.")
    parser.add_argument(
        "--once",
        action="store_true",
        help="run one sync and exit instead of entering 30-minute daemon mode",
    )
    parser.add_argument(
        "--validate-config",
        action="store_true",
        help="validate local configuration and exit without contacting Tally or Supabase",
    )
    arguments = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] [%(levelname)s] %(message)s",
    )

    if arguments.validate_config:
        try:
            validate_configuration()
        except SyncError as error:
            logger.error("Configuration validation failed: %s", error)
            return 1
        logger.log(SUCCESS_LEVEL, "Configuration validation complete.")
        return 0

    if not arguments.once:
        return run_daemon()

    try:
        voucher_count, summary_count = run_sync()
    except SyncError as error:
        logger.error("Tally sync failed: %s", error)
        return 1
    logger.log(
        SUCCESS_LEVEL,
        f"Tally sync complete: {voucher_count} vouchers and "
        f"{summary_count} monthly summaries upserted.",
    )
    return 0


_daemon_stop_event: threading.Event | None = None
_shutdown_flush_enabled = False
_shutdown_flush_started = False


def _request_daemon_shutdown(signum: int, frame: object) -> None:
    del frame
    if _daemon_stop_event is not None:
        logger.info(
            "Shutdown signal %s received; stopping after the current sync.",
            signum,
        )
        _daemon_stop_event.set()


def _flush_on_exit() -> None:
    global _shutdown_flush_started
    if not _shutdown_flush_enabled or _shutdown_flush_started:
        return
    _shutdown_flush_started = True
    logger.info("Running final sync before daemon shutdown.")
    try:
        voucher_count, summary_count = run_sync()
        logger.log(
            SUCCESS_LEVEL,
            "Final sync complete: %d vouchers and %d monthly summaries upserted.",
            voucher_count,
            summary_count,
        )
    except Exception:
        logger.exception("Final sync failed during daemon shutdown.")


def run_daemon(interval_seconds: int = SYNC_INTERVAL_SECONDS) -> int:
    global _daemon_stop_event, _shutdown_flush_enabled, _shutdown_flush_started
    if interval_seconds <= 0:
        raise ValueError("The sync interval must be greater than zero.")

    stop_event = threading.Event()
    _daemon_stop_event = stop_event
    _shutdown_flush_enabled = True
    _shutdown_flush_started = False
    previous_handlers = []
    signal_numbers = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGBREAK"):
        signal_numbers.append(signal.SIGBREAK)
    for signum in signal_numbers:
        previous_handlers.append(
            (signum, signal.signal(signum, _request_daemon_shutdown))
        )

    atexit_registered = False
    try:
        atexit.register(_flush_on_exit)
        atexit_registered = True
        logger.info(
            "FINORA sync daemon started; syncing every %d seconds.",
            interval_seconds,
        )
        while not stop_event.is_set():
            next_interval = interval_seconds
            try:
                voucher_count, summary_count = run_sync()
                logger.log(
                    SUCCESS_LEVEL,
                    "Sync complete: %d vouchers and %d monthly summaries upserted.",
                    voucher_count,
                    summary_count,
                )
                next_interval = _adaptive_poll_interval(voucher_count, interval_seconds)
            except SyncError as error:
                logger.error("Scheduled sync failed: %s", error)
            except Exception:
                logger.exception("Unexpected error during scheduled sync.")

            if not stop_event.wait(next_interval):
                continue
            break
    except KeyboardInterrupt:
        stop_event.set()
    finally:
        _flush_on_exit()
        if atexit_registered:
            atexit.unregister(_flush_on_exit)
        for signum, previous_handler in previous_handlers:
            signal.signal(signum, previous_handler)
        _daemon_stop_event = None
        _shutdown_flush_enabled = False
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
