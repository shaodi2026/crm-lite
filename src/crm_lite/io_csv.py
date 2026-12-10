"""CSV import/export.

Import contract:

- Bad rows never abort the batch. Every rejected row is reported as a
  :class:`CsvError` with a 1-based line number (the header is line 1,
  the first data row is line 2) and a concrete reason.
- Headers may be English field names, common English aliases, or
  Chinese aliases (see ``HEADER_ALIASES``); an explicit ``field_map``
  (source header -> field name) overrides alias detection. Unknown
  columns are reported as warnings in the import report, not silently
  dropped.
- Money is parsed with ``Decimal``: thousands separators and a
  leading ``¥``/``$`` are accepted; NaN, infinities, and negatives are
  rejected per row. Dates accept ``YYYY-MM-DD``, ``YYYY/MM/DD`` and
  ``YYYY.MM.DD`` (a trailing time part is ignored).
- Duplicate ids follow ``duplicate_policy``: ``"error"`` (default,
  the 0.1 behavior: the later row is an error), ``"skip"`` (later row
  skipped and listed in the report), or ``"merge"`` (later row merged
  into the first occurrence with :func:`crm_lite.dedupe.merge_pair`,
  listed in the report).
- Tags split on ``;``, ``；``, ``,``, ``、`` or ``|``.
- Rows with more columns than the header are errors; blank lines are
  skipped by the CSV reader itself.

``import_csv`` keeps the 0.1 signature returning ``(customers,
errors)``; :func:`import_csv_report` returns the full report.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .dedupe import merge_pair
from .models import Customer, Stage

FIELDS = ["id", "name", "company", "email", "phone", "tags", "stage",
          "total_amount", "deal_count", "created_at", "owner", "expected_amount", "notes"]

HEADER_ALIASES: dict[str, str] = {
    # canonical names map to themselves
    **{name: name for name in FIELDS},
    # English aliases
    "customer_id": "id", "customerid": "id", "cid": "id",
    "full_name": "name", "customer_name": "name", "contact_name": "name",
    "company_name": "company", "organization": "company", "org": "company",
    "mail": "email", "e_mail": "email", "email_address": "email",
    "mobile": "phone", "tel": "phone", "telephone": "phone", "phone_number": "phone",
    "tag": "tags", "labels": "tags",
    "status": "stage", "pipeline_stage": "stage",
    "amount": "total_amount", "total": "total_amount", "revenue": "total_amount",
    "deals": "deal_count", "orders": "deal_count", "dealcount": "deal_count",
    "created": "created_at", "created_date": "created_at", "create_date": "created_at",
    "note": "notes", "remark": "notes", "remarks": "notes", "comment": "notes",
    "sales_owner": "owner", "assignee": "owner", "salesperson": "owner",
    "expected": "expected_amount", "deal_value": "expected_amount", "pipeline_amount": "expected_amount",
    # Chinese aliases
    "编号": "id", "客户编号": "id", "客户id": "id", "客户ID": "id",
    "姓名": "name", "客户姓名": "name", "联系人": "name", "名字": "name",
    "公司": "company", "公司名": "company", "公司名称": "company", "单位": "company",
    "邮箱": "email", "电子邮箱": "email", "邮件": "email",
    "电话": "phone", "手机号": "phone", "手机": "phone", "联系电话": "phone",
    "标签": "tags",
    "阶段": "stage", "销售阶段": "stage", "状态": "stage",
    "累计金额": "total_amount", "金额": "total_amount", "成交金额": "total_amount", "累计成交": "total_amount",
    "成交次数": "deal_count", "次数": "deal_count", "订单数": "deal_count",
    "创建日期": "created_at", "创建时间": "created_at", "录入日期": "created_at",
    "备注": "notes", "说明": "notes",
    "负责人": "owner", "销售": "owner", "跟进人": "owner",
    "预计金额": "expected_amount", "商机金额": "expected_amount", "预估金额": "expected_amount",
}

_TAG_SPLIT_RE = re.compile(r"[;；,，、|]")
_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d")


@dataclass
class CsvError:
    line: int
    message: str

    def __str__(self) -> str:
        return f"line {self.line}: {self.message}"


@dataclass
class ImportReport:
    customers: list[Customer] = field(default_factory=list)
    errors: list[CsvError] = field(default_factory=list)
    skipped: list[CsvError] = field(default_factory=list)
    merged: list[CsvError] = field(default_factory=list)
    warnings: list[CsvError] = field(default_factory=list)
    field_map: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary(self) -> str:
        return (
            f"imported={len(self.customers)} errors={len(self.errors)} "
            f"skipped={len(self.skipped)} merged={len(self.merged)} warnings={len(self.warnings)}"
        )


def export_csv(customers: list[Customer]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=FIELDS)
    writer.writeheader()
    for c in sorted(customers, key=lambda x: x.id):
        writer.writerow({
            "id": c.id,
            "name": c.name,
            "company": c.company,
            "email": c.email,
            "phone": c.phone,
            "tags": ";".join(sorted(c.tags)),
            "stage": c.stage.value,
            "total_amount": f"{c.total_amount:.2f}",
            "deal_count": c.deal_count,
            "created_at": c.created_at.isoformat(),
            "owner": c.owner,
            "expected_amount": f"{c.expected_amount:.2f}",
            "notes": c.notes,
        })
    return buf.getvalue()


def export_csv_file(customers: list[Customer], path: str | Path) -> None:
    Path(path).write_text(export_csv(customers), encoding="utf-8")


def export_segment(
    customers: list[Customer],
    *,
    tags: list[str] | None = None,
    tag_mode: str = "any",
    stages: list[Stage] | None = None,
    tiers: list[str] | None = None,
    owner: str | None = None,
    min_amount: float | None = None,
    tier_config=None,
) -> str:
    """Export only the segment matching all given criteria (AND)."""
    from .tiers import classify

    if tag_mode not in ("any", "all"):
        raise ValueError("tag_mode must be 'any' or 'all'")
    wanted_tags = {t.strip() for t in (tags or []) if t.strip()}
    selected = []
    for c in customers:
        if wanted_tags:
            if tag_mode == "any" and not (c.tags & wanted_tags):
                continue
            if tag_mode == "all" and not wanted_tags.issubset(c.tags):
                continue
        if stages and c.stage not in stages:
            continue
        if tiers and classify(c, tier_config) not in tiers:
            continue
        if owner is not None and c.owner != owner:
            continue
        if min_amount is not None and c.total_amount < min_amount:
            continue
        selected.append(c)
    return export_csv(selected)


def _resolve_field_map(
    fieldnames: list[str],
    field_map: dict[str, str] | None,
    report: ImportReport,
) -> dict[str, str]:
    resolved: dict[str, str] = {}
    explicit = field_map or {}
    for raw_header in fieldnames:
        header = (raw_header or "").strip()
        if header in explicit:
            target = explicit[header]
            if target not in FIELDS:
                report.errors.append(CsvError(1, f"field_map target is not a known field: {target!r}"))
                continue
            resolved[raw_header] = target
            continue
        target = HEADER_ALIASES.get(header) or HEADER_ALIASES.get(header.lower())
        if target is None:
            report.warnings.append(CsvError(1, f"unknown column ignored: {header!r}"))
            continue
        if target in resolved.values():
            report.warnings.append(CsvError(1, f"duplicate column for field {target!r}: {header!r} ignored"))
            continue
        resolved[raw_header] = target
    report.field_map = dict(resolved)
    return resolved


def _parse_money(raw: str, field_name: str) -> float:
    text = raw.strip().replace(",", "").replace("，", "")
    for prefix in ("¥", "￥", "$"):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    if not text:
        return 0.0
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"{field_name} is not a number: {raw!r}") from None
    if not value.is_finite():
        raise ValueError(f"{field_name} is not a finite number: {raw!r}")
    if value < 0:
        raise ValueError(f"{field_name} must be >= 0: {raw!r}")
    return float(value)


def _parse_deals(raw: str) -> int:
    text = raw.strip()
    if not text:
        return 0
    try:
        return int(text)
    except ValueError:
        pass
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"deal_count is not an integer: {raw!r}") from None
    if value != value.to_integral_value():
        raise ValueError(f"deal_count is not an integer: {raw!r}")
    return int(value)


def _parse_date(raw: str) -> date:
    text = raw.strip()
    if not text:
        return date.today()
    candidate = text.replace("T", " ").split(" ")[0]
    from datetime import datetime

    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"created_at is not a valid date: {raw!r}")


def _parse_tags(raw: str) -> set[str]:
    return {t.strip() for t in _TAG_SPLIT_RE.split(raw or "") if t.strip()}


def import_csv_report(
    text: str,
    *,
    field_map: dict[str, str] | None = None,
    duplicate_policy: str = "error",
) -> ImportReport:
    if duplicate_policy not in ("error", "skip", "merge"):
        raise ValueError("duplicate_policy must be 'error', 'skip' or 'merge'")
    report = ImportReport()
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        report.errors.append(CsvError(1, "empty CSV: missing header"))
        return report
    resolved = _resolve_field_map([h for h in reader.fieldnames if h is not None], field_map, report)
    mapped_fields = set(resolved.values())
    missing = [f for f in ("id", "name") if f not in mapped_fields]
    if missing:
        report.errors.append(CsvError(1, f"missing required column(s): {', '.join(missing)}"))
        return report

    by_id: dict[str, Customer] = {}
    for row in reader:
        line = reader.line_num
        try:
            if None in row and row[None]:
                raise ValueError(f"too many columns: expected {len(reader.fieldnames)}, got extra {row[None]!r}")
            values: dict[str, str] = {}
            for raw_header, target in resolved.items():
                values[target] = (row.get(raw_header) or "").strip()
            cid = values.get("id", "")
            name = values.get("name", "")
            if not cid:
                raise ValueError("id is empty")
            if not name:
                raise ValueError("name is empty")
            cust = Customer(
                id=cid,
                name=name,
                company=values.get("company", ""),
                email=values.get("email", ""),
                phone=values.get("phone", ""),
                tags=_parse_tags(values.get("tags", "")),
                stage=Stage.from_value(values.get("stage") or "lead"),
                total_amount=_parse_money(values.get("total_amount", ""), "total_amount"),
                deal_count=_parse_deals(values.get("deal_count", "")),
                created_at=_parse_date(values.get("created_at", "")),
                notes=values.get("notes", ""),
                owner=values.get("owner", ""),
                expected_amount=_parse_money(values.get("expected_amount", ""), "expected_amount"),
            )
            if cid in by_id:
                if duplicate_policy == "error":
                    raise ValueError(f"duplicate id: {cid}")
                if duplicate_policy == "skip":
                    report.skipped.append(CsvError(line, f"duplicate id skipped: {cid}"))
                    continue
                merged, _audit = merge_pair(by_id[cid], cust)
                by_id[cid] = merged
                report.merged.append(CsvError(line, f"duplicate id merged: {cid}"))
                continue
            by_id[cid] = cust
        except (ValueError, KeyError) as exc:
            report.errors.append(CsvError(line, str(exc)))
    report.customers = [by_id[cid] for cid in by_id]
    return report


def import_csv(text: str) -> tuple[list[Customer], list[CsvError]]:
    report = import_csv_report(text)
    return report.customers, report.errors


def import_csv_file(path: str | Path) -> tuple[list[Customer], list[CsvError]]:
    return import_csv(Path(path).read_text(encoding="utf-8"))
