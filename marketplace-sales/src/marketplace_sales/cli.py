import argparse
import csv
import json
from .ledger import Ledger, Sale


def main():
    parser = argparse.ArgumentParser(description="WB/Ozon sales ledger")
    parser.add_argument("--db", default="sales.sqlite3")
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import-csv")
    importer.add_argument("file")
    summary = commands.add_parser("summary")
    summary.add_argument("--since", default="0001-01-01")
    summary.add_argument("--until", default="9999-12-31")
    args = parser.parse_args()
    try:
        with Ledger(args.db) as ledger:
            if args.command == "import-csv":
                with open(args.file, encoding="utf-8-sig", newline="") as source:
                    sales = [Sale(**{**row, "quantity": int(row["quantity"])}) for row in csv.DictReader(source)]
                print(json.dumps({"processed": ledger.import_sales(sales)}))
            else:
                print(json.dumps(ledger.summary(args.since, args.until), ensure_ascii=False))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
