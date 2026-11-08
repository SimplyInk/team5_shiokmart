-- Run as root AFTER loading data/sql/shiokmart_commerce.sql (SETUP.md, step 5).
-- Creates the read-only application account. Column-level SELECT only: the app
-- never sees customer_name, customer_phone or refunds.reason (PDPA, free text).
-- The password is a local development value; change it if the port is ever shared.
CREATE USER IF NOT EXISTS 'shiokmart_reader'@'%' IDENTIFIED BY 'shiokmart_reader_password';
GRANT SELECT (sku, product_name, brand, unit_price, net_weight_g, storage_type, status)
  ON shiokmart.catalog TO 'shiokmart_reader'@'%';
GRANT SELECT (order_id, order_date, order_total, shipping_fee, channel, status)
  ON shiokmart.orders TO 'shiokmart_reader'@'%';
GRANT SELECT (line_id, order_id, sku, qty, unit_price)
  ON shiokmart.order_items TO 'shiokmart_reader'@'%';
GRANT SELECT (refund_id, order_id, refund_date, refund_amount, status)
  ON shiokmart.refunds TO 'shiokmart_reader'@'%';
