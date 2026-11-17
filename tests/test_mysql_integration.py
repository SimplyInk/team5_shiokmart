"""Opt-in real MySQL integration; creates and removes its own isolated container.

RUN_MYSQL_INTEGRATION=1 python -m unittest tests.test_mysql_integration -v
No existing database or container is modified.
"""

import os
import secrets
import subprocess
import tempfile
import time
import unittest
import uuid
from dataclasses import replace
from pathlib import Path

import pymysql

from shiokmart.config import settings
from shiokmart.data import CommerceRepository, SourceError
from shiokmart.tools import EnquiryTools
from tests.conftest import sources_in


@unittest.skipUnless(os.getenv("RUN_MYSQL_INTEGRATION") == "1", "Opt-in isolated Docker/MySQL test")
class MySQLIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.name = "shiokmart-eval-" + uuid.uuid4().hex[:12]
        cls.password = secrets.token_urlsafe(24)
        cls.root_password = secrets.token_urlsafe(24)
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        subprocess.run(
            ["docker", "run", "--detach", "--name", cls.name,
             "-p", "127.0.0.1::3306", "-e", f"MYSQL_ROOT_PASSWORD={cls.root_password}",
             "-e", "MYSQL_ROOT_HOST=%", "mysql:8.4"], check=True, capture_output=True,
        )
        cls.addClassCleanup(
            subprocess.run, ["docker", "rm", "--force", cls.name],
            check=True, capture_output=True,
        )
        mapping = subprocess.run(["docker", "port", cls.name, "3306"],
                                 check=True, capture_output=True, text=True).stdout.strip()
        cls.port = int(mapping.rsplit(":", 1)[1])
        deadline = time.monotonic() + 120
        while True:
            try:
                admin = pymysql.connect(host="127.0.0.1", port=cls.port, user="root",
                                        password=cls.root_password, connect_timeout=2)
                break
            except pymysql.err.OperationalError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Isolated MySQL did not become ready.")
                time.sleep(1)
        with admin:
            with admin.cursor() as cursor:
                cursor.execute("CREATE DATABASE shiokmart")
                cursor.execute("USE shiokmart")
                cursor.execute(
                    "CREATE TABLE catalog (sku VARCHAR(12), product_name VARCHAR(90), "
                    "brand VARCHAR(40), unit_price DECIMAL(7,2), net_weight_g INT, "
                    "storage_type VARCHAR(10), status VARCHAR(10))"
                )
                cursor.execute(
                    "CREATE TABLE orders (order_id INT PRIMARY KEY, order_date DATE, "
                    "customer_name VARCHAR(60), customer_phone VARCHAR(12), order_total DECIMAL(8,2), "
                    "shipping_fee DECIMAL(5,2), channel VARCHAR(10), status VARCHAR(16))"
                )
                cursor.execute(
                    "CREATE TABLE order_items (line_id INT PRIMARY KEY, order_id INT, "
                    "sku VARCHAR(12), qty INT, unit_price DECIMAL(7,2))"
                )
                cursor.execute(
                    "CREATE TABLE refunds (refund_id INT PRIMARY KEY, order_id INT, "
                    "refund_date DATE, refund_amount DECIMAL(8,2), reason VARCHAR(80), status VARCHAR(10))"
                )
                cursor.execute(
                    "INSERT INTO catalog VALUES ('SM-1001','Demo Snack','Demo',3.50,100,'ambient','ACTIVE'),"
                    "('SMX-123','Demo Snack','Demo',2.50,100,'ambient','ACTIVE')"
                )
                cursor.execute(
                    "INSERT INTO orders VALUES (100208,'2026-06-01','Synthetic Person',"
                    "'81234567',10,1,'APP','PARTIAL_REFUND')"
                )
                cursor.execute("INSERT INTO order_items VALUES (1,100208,'SM-1001',2,3.50)")
                cursor.execute(
                    "INSERT INTO refunds VALUES (1,100208,'2026-06-03',3.50,'synthetic','PENDING')"
                )
                cursor.execute("CREATE USER 'shiokmart_reader'@'%%' IDENTIFIED BY %s", (cls.password,))
                # Same column lists as scripts/setup/mysql_schema.sql (no PII, no refund reason).
                reader_columns = {
                    "catalog": "sku, product_name, brand, unit_price, net_weight_g, storage_type, status",
                    "orders": "order_id, order_date, order_total, shipping_fee, channel, status",
                    "order_items": "line_id, order_id, sku, qty, unit_price",
                    "refunds": "refund_id, order_id, refund_date, refund_amount, status",
                }
                for table, columns in reader_columns.items():
                    cursor.execute(f"GRANT SELECT ({columns}) ON shiokmart.{table} TO 'shiokmart_reader'@'%'")
            admin.commit()
        cls.config = replace(settings, mysql_port=cls.port, mysql_user="shiokmart_reader", mysql_password=cls.password)
        cls.repo = CommerceRepository(cls.config)
        cls.tools = EnquiryTools(cls.repo, sources_in(Path(cls.temp.name)))

    def test_all_four_tables_and_decimal_totals(self):
        result = self.tools.order_enquiry_tool(100208)
        self.assertIn("line total SGD 7.00", result.render())
        self.assertIn("Refund 1: PENDING", result.render())
        self.assertIn("shiokmart.order_items", result.sources)
        self.assertNotIn("Synthetic Person", result.render())
        self.assertNotIn("81234567", result.render())
        smx = self.repo.products("SMX-123")
        self.assertEqual([row["sku"] for row in smx], ["SM-1001"])  # SMX- is an alias of its SM- twin
        self.assertEqual(smx[0]["alias_of"], "SMX-123")

    def test_readonly_account_rejects_writes(self):
        with pymysql.connect(host="127.0.0.1", port=self.port, user="shiokmart_reader",
                             password=self.password) as reader:
            with reader.cursor() as cursor, self.assertRaises(pymysql.MySQLError):
                cursor.execute("DELETE FROM shiokmart.orders WHERE order_id=100208")
        self.assertIsNotNone(self.repo.order(100208))

    def test_wrong_credentials_honest_failure(self):
        repo = CommerceRepository(replace(self.config, mysql_password="deliberately-wrong"))
        with self.assertRaises(SourceError):
            repo.order(100208)

    def test_query_parameterization_blocks_injection(self):
        self.assertEqual(self.repo.products("' OR 1=1 --"), [])
