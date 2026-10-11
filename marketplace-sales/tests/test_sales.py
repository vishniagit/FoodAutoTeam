import unittest
from unittest.mock import patch
from marketplace_sales import Ledger, Sale, OzonClient, WildberriesClient


class LedgerTests(unittest.TestCase):
    def test_reimport_correction_returns_and_date_filter(self):
        with Ledger(":memory:") as ledger:
            sale = Sale("wb", "1", "sku", "2026-10-10", 2, "1200.50")
            ledger.import_sales([sale, sale])
            ledger.import_sales([Sale("wb", "2", "sku", "2026-10-10", 1, "600.25", "return")])
            self.assertEqual(ledger.summary(), [{"marketplace": "wb", "net_quantity": 1, "net_amount_rub": "600.25"}])
            self.assertEqual(ledger.summary(until="2026-10-09"), [])
            ledger.import_sales([Sale("wb", "1", "sku", "2026-10-10", 2, "1300.50")])
            self.assertEqual(ledger.summary()[0]["net_amount_rub"], "700.25")

    def test_invalid_batch_is_atomic(self):
        with Ledger(":memory:") as ledger:
            with self.assertRaises(ValueError):
                ledger.import_sales([Sale("ozon", "1", "sku", "2026-10-10", 1, "1.00"),
                                     Sale("ozon", "2", "sku", "2026-10-10", 1, "1.001")])
            self.assertEqual(ledger.summary(), [])
            for amount in ["NaN", "Infinity", "-1", "oops"]:
                with self.assertRaises(ValueError):
                    Sale("wb", "1", "sku", "2026-10-10", 1, amount).values()

    def test_clients_use_credentials_and_restrict_endpoints(self):
        with patch("marketplace_sales.clients._request", return_value=[]) as request:
            WildberriesClient("test-token").sales_page("2026-10-10")
            self.assertEqual(request.call_args.args[1]["Authorization"], "test-token")
            client = OzonClient("test-client", "test-key")
            client.read("/v4/posting/fbs/list", {})
            self.assertEqual(request.call_args.args[1]["Client-Id"], "test-client")
            with self.assertRaises(ValueError):
                client.read("/v1/product/import", {})
        with self.assertRaises(ValueError):
            WildberriesClient("")
        with self.assertRaises(ValueError):
            OzonClient("", "")
