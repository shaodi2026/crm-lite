"""CSV import/export. Bad rows are reported with 1-based line numbers
(the header is line 1, so the first data row is line 2)."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .models import Customer, Stage

FIELDS = ["id", "name", "company", "email", "phone", "tags", "stage", "total_amount", "deal_count", "created_at", "notes"]


@dataclass
class CsvError:
    line: int
    message: str

    def __str__(self) -> str:
        return f"line {self.line}: {self.message}"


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
            "notes": c.notes,
        })
    return buf.getvalue()


def export_csv_file(customers: list[Customer], path: str | Path) -> None:
    Path(path).write_text(export_csv(customers), encoding="utf-8")


def import_csv(text: str) -> tuple[list[Customer], list[CsvError]]:
    customers: list[Customer] = []
    errors: list[CsvError] = []
    seen_ids: set[str] = set()
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return [], [CsvError(1, "empty CSV: missing header")]
    missing = [f for f in ("id", "name") if f not in reader.fieldnames]
    if missing:
        return [], [CsvError(1, f"missing required column(s): {', '.join(missing)}")]

    for row in reader:
        line = reader.line_num
        try:
            cid = (row.get("id") or "").strip()
            name = (row.get("name") or "").strip()
            if not cid:
                raise ValueError("id is empty")
            if not name:
                raise ValueError("name is empty")
            if cid in seen_ids:
                raise ValueError(f"duplicate id: {cid}")
            stage_raw = (row.get("stage") or "lead").strip() or "lead"
            stage = Stage.from_value(stage_raw)
            amount_raw = (row.get("total_amount") or "0").strip() or "0"
            try:
                amount = float(amount_raw)
            except ValueError:
                raise ValueError(f"total_amount is not a number: {amount_raw!r}") from None
            deals_raw = (row.get("deal_count") or "0").strip() or "0"
            try:
                deals = int(deals_raw)
            except ValueError:
                raise ValueError(f"deal_count is not an integer: {deals_raw!r}") from None
            created_raw = (row.get("created_at") or "").strip()
            created = date.fromisoformat(created_raw) if created_raw else date.today()
            tags = {t.strip() for t in (row.get("tags") or "").split(";") if t.strip()}
            cust = Customer(
                id=cid,
                name=name,
                company=(row.get("company") or "").strip(),
                email=(row.get("email") or "").strip(),
                phone=(row.get("phone") or "").strip(),
                tags=tags,
                stage=stage,
                total_amount=amount,
                deal_count=deals,
                created_at=created,
                notes=(row.get("notes") or "").strip(),
            )
            seen_ids.add(cid)
            customers.append(cust)
        except (ValueError, KeyError) as exc:
            errors.append(CsvError(line, str(exc)))
    return customers, errors


def import_csv_file(path: str | Path) -> tuple[list[Customer], list[CsvError]]:
    return import_csv(Path(path).read_text(encoding="utf-8"))
