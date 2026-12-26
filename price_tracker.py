#!/usr/bin/env python3
"""Track product prices from the command line and keep their history."""

import argparse
import csv
import math
import re
import sqlite3
import sys
from decimal import Decimal, InvalidOperation
from typing import List, Optional

from extractor import ExtractionError, Price, extract_price
from fetcher import MIN_DELAY, FetchError, PoliteFetcher, validate_url
from storage import Storage, StorageError


def money(amount, currency: str) -> str:
    return f"{amount} {currency}".strip()


def describe_change(previous, price: Price) -> str:
    if previous is None:
        return "primer registro"
    if previous["currency"] != price.currency:
        return "moneda distinta, no comparable"
    old = Decimal(previous["amount"])
    difference = price.amount - old
    if difference == 0:
        return "sin cambios"
    percent = f", {difference / old * 100:+.1f}%" if old else ""
    return f"{'baja' if difference < 0 else 'sube'} {difference:+}{percent}"


def cmd_add(args, storage: Storage) -> int:
    validate_url(args.url)
    product_id = storage.add_product(args.name, args.url, args.pattern, args.target)
    print(f"Producto {product_id} añadido: {args.name}")
    return 0


def cmd_list(args, storage: Storage) -> int:
    products = storage.products()
    if not products:
        print("No hay productos. Añade uno con: add NOMBRE URL")
    for product in products:
        last = storage.last_price(product["id"])
        current = money(last["amount"], last["currency"]) if last else "sin datos"
        target = f" (objetivo: {product['target']})" if product["target"] else ""
        print(f"[{product['id']}] {product['name']}: {current}{target}\n    {product['url']}")
    return 0


def cmd_check(args, storage: Storage, fetcher=None) -> int:
    products = [storage.product(args.id)] if args.id is not None else storage.products()
    if not products:
        print("No hay productos que comprobar.")
        return 0
    fetcher = fetcher or PoliteFetcher(delay=args.delay, timeout=args.timeout)
    failures = 0
    for product in products:
        try:
            price = extract_price(fetcher.fetch(product["url"]), product["pattern"])
        except (FetchError, ExtractionError) as error:
            failures += 1
            print(f"[{product['id']}] {product['name']}: ERROR: {error}", file=sys.stderr)
            continue
        change = describe_change(storage.last_price(product["id"]), price)
        storage.add_price(product["id"], price.amount, price.currency)
        print(f"[{product['id']}] {product['name']}: "
              f"{money(price.amount, price.currency)} ({change})")
        if product["target"] and price.amount <= Decimal(product["target"]):
            print(f"    ¡Precio objetivo alcanzado! (<= {product['target']})")
    return 1 if failures else 0


def cmd_history(args, storage: Storage) -> int:
    rows = storage.history(args.id)
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["checked_at", "amount", "currency"])
            writer.writerows(tuple(row) for row in rows)
        print(f"{len(rows)} registros exportados a {args.csv}")
        return 0
    print(storage.product(args.id)["name"])
    if not rows:
        print("  Sin registros todavía.")
        return 0
    for row in rows:
        print(f"  {row['checked_at']}  {money(row['amount'], row['currency'])}")
    currency = rows[-1]["currency"]
    amounts = [Decimal(row["amount"]) for row in rows if row["currency"] == currency]
    print(f"  Mínimo: {money(min(amounts), currency)} | "
          f"Máximo: {money(max(amounts), currency)}")
    return 0


def cmd_remove(args, storage: Storage) -> int:
    storage.remove_product(args.id)
    print(f"Producto {args.id} eliminado junto con su historial.")
    return 0


def positive_decimal(value: str) -> Decimal:
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"número no válido: {value}") from None
    if not number.is_finite() or number <= 0:
        raise argparse.ArgumentTypeError("debe ser un número mayor que cero")
    return number


def seconds(value: str) -> float:
    try:
        number = float(value)
    except ValueError:
        number = math.nan
    if not math.isfinite(number) or number < MIN_DELAY:
        raise argparse.ArgumentTypeError(f"debe ser un número >= {MIN_DELAY:g}")
    return number


def regex(value: str) -> str:
    try:
        re.compile(value)
    except re.error as error:
        raise argparse.ArgumentTypeError(f"expresión regular no válida: {error}") from None
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="price_tracker.py",
        description="Sigue el precio de productos y guarda su historial.",
    )
    parser.add_argument("--db", default="prices.db",
                        help="base de datos SQLite (por defecto: prices.db)")
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="añade un producto")
    add.add_argument("name", help="nombre del producto")
    add.add_argument("url", help="URL de la página del producto")
    add.add_argument("--target", type=positive_decimal, help="avisa si baja a este precio")
    add.add_argument("--pattern", type=regex,
                     help="regex para extraer el precio (usa el primer grupo)")
    add.set_defaults(func=cmd_add)

    listing = commands.add_parser("list", help="lista los productos")
    listing.set_defaults(func=cmd_list)

    check = commands.add_parser("check", help="consulta y registra los precios")
    check.add_argument("id", type=int, nargs="?", help="solo este producto")
    check.add_argument("--delay", type=seconds, default=5.0,
                       help="segundos entre peticiones al mismo sitio (mínimo 1, por defecto 5)")
    check.add_argument("--timeout", type=seconds, default=15.0,
                       help="tiempo máximo por petición en segundos (por defecto 15)")
    check.set_defaults(func=cmd_check)

    history = commands.add_parser("history", help="muestra o exporta el historial")
    history.add_argument("id", type=int)
    history.add_argument("--csv", metavar="ARCHIVO", help="exporta a un archivo CSV")
    history.set_defaults(func=cmd_history)

    remove = commands.add_parser("remove", help="elimina un producto y su historial")
    remove.add_argument("id", type=int)
    remove.set_defaults(func=cmd_remove)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    try:
        with Storage(args.db) as storage:
            return args.func(args, storage)
    except (StorageError, FetchError, sqlite3.Error, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrumpido.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
