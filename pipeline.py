"""Offline study pipeline; SQLite and CSV only, synthetic data."""
import argparse
import csv
import html
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

COLUMNS = ("order_id", "order_date", "channel", "status", "amount_brl")
STATUSES = {"paid", "canceled", "refunded"}
CHANNELS = {"online", "store"}
MONEY = re.compile(r"^[0-9]{1,9}(?:\.[0-9]{1,2})?$")
ORDER_ID = re.compile(r"^O-[0-9]{3,9}$")

def validate(row):
    if None in row or any(row.get(k) is None for k in COLUMNS):
        raise ValueError("invalid column count")
    order_id, day, channel, status, amount = (row[k].strip() for k in COLUMNS)
    if not ORDER_ID.fullmatch(order_id):
        raise ValueError("invalid order_id")
    parsed_day = date.fromisoformat(day)
    if parsed_day.isoformat() != day:
        raise ValueError("date must be YYYY-MM-DD")
    if channel not in CHANNELS or status not in STATUSES:
        raise ValueError("invalid channel or status")
    if not MONEY.fullmatch(amount):
        raise ValueError("invalid amount")
    try:
        cents = int(Decimal(amount) * 100)
    except InvalidOperation as e:
        raise ValueError("invalid amount") from e
    if cents <= 0:
        raise ValueError("amount must be positive")
    return order_id, day, channel, status, cents

def read_validate(path):
    groups = defaultdict(list)
    rejected = []
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ValueError("unexpected CSV schema")
        for line, row in enumerate(reader, start=2):
            try:
                valid = validate(row)
                groups[valid[0]].append((line, valid))
            except (ValueError, TypeError) as exc:
                rejected.append((line, row.get("order_id") or "", "invalid", str(exc)))
    return groups, rejected

def deduplicate(groups, rejected):
    accepted = []
    rejected = list(rejected)
    for order_id, entries in sorted(groups.items()):
        if len({row for _, row in entries}) != 1:
            rejected.extend((line, order_id, "conflict", "conflicting order records") for line, _ in entries)
            continue
        accepted.append(entries[0][1])
        rejected.extend((line, order_id, "duplicate", "identical copy") for line, _ in entries[1:])
    return accepted, sorted(rejected)

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    order_date TEXT NOT NULL,
    channel TEXT NOT NULL CHECK(channel IN ('online','store')),
    status TEXT NOT NULL CHECK(status IN ('paid','canceled','refunded')),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0)
);
"""
KPI_SQL = """
SELECT substr(order_date,1,7) AS month, channel,
       count(*) AS order_count,
       SUM(CASE WHEN status='paid' THEN 1 ELSE 0 END) AS paid_count,
       SUM(CASE WHEN status='paid' THEN amount_cents ELSE 0 END) AS paid_cents,
       SUM(CASE WHEN status='refunded' THEN amount_cents ELSE 0 END) AS refunded_cents
FROM orders GROUP BY month, channel ORDER BY month, channel;
"""
def persist(db, accepted):
    with closing(sqlite3.connect(db)) as con:
        con.executescript(SCHEMA)
        # Snapshot replacement is atomic and idempotent, not an incremental ledger.
        with con:
            con.execute("DELETE FROM orders")
            con.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?)", accepted)
        return con.execute(KPI_SQL).fetchall()

def format_brl(cents):
    return f"{Decimal(cents)/100:.2f}"

def kpi_rows(raw):
    for month, channel, count, paid_count, paid, refunded in raw:
        ticket = "" if not paid_count else f"{Decimal(paid)/100/paid_count:.2f}"
        yield (month, channel, count, paid_count, format_brl(paid), format_brl(refunded), ticket)

def render(out, rows, accepted, rejected):
    columns = ("month", "channel", "order_count", "paid_count", "paid_brl", "refunded_brl", "avg_paid_ticket_brl")
    with (out / "kpis.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        writer.writerows(rows)
    with (out / "quality.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(("line", "order_id", "reason", "detail"))
        # Avoid spreadsheet formula injection from arbitrary rejected IDs.
        for line, order_id, reason, detail in rejected:
            fields = [order_id, reason, detail]
            fields = [("’" + x) if x.lstrip().startswith(("=", "+", "-", "@")) else x for x in fields]
            writer.writerow((line, *fields))
    def tr(values, tag):
        return "<tr>" + "".join(f"<{tag}>{html.escape(str(v))}</{tag}>" for v in values) + "</tr>"
    table = tr(columns, "th") + "".join(tr(row, "td") for row in rows)
    page = f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<title>Pedidos fictícios — qualidade e BI</title>
<style>body{{font:16px system-ui;max-width:1000px;margin:40px auto;padding:0 16px}} table{{border-collapse:collapse;width:100%}} th,td{{border:1px solid #bbb;padding:8px}} th{{background:#e2eef7}} caption{{text-align:left;padding:10px}}</style>
<h1>Indicadores de pedidos</h1><p>Dados fictícios. Aceitos: {len(accepted)}; rejeitados: {len(rejected)}.</p>
<table><caption>Agregação mensal por canal</caption>{table}</table>
<p>Pago e reembolsado são categorias distintas do snapshot. Não representam um fluxo de caixa real. Ticket: média dos pedidos pagos; vazio se nenhum.</p></html>"""
    (out / "dashboard.html").write_text(page, encoding="utf-8")

def run(source, output):
    groups, rejected = read_validate(source)
    accepted, rejected = deduplicate(groups, rejected)
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    rows = list(kpi_rows(persist(out / "orders.sqlite3", accepted)))
    render(out, rows, accepted, rejected)
    return len(accepted), len(rejected)

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Pipeline de pedidos fictícios")
    cli.add_argument("--input", type=Path, default=Path("data/orders.csv"))
    cli.add_argument("--output", type=Path, default=Path("out"))
    args = cli.parse_args()
    accepted, rejected = run(args.input, args.output)
    print(f"accepted={accepted} rejected={rejected}")
