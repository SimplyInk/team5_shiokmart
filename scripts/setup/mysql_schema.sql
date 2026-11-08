-- Run as an administrator AFTER importing the commerce dump.
-- The account stays locked until you set its password locally and unlock it.
-- '%' supports a loopback-published development container; restrict the host
-- to the application host for production.
CREATE USER IF NOT EXISTS 'shiokmart_reader'@'%' ACCOUNT LOCK;
GRANT SELECT ON shiokmart.catalog TO 'shiokmart_reader'@'%';
GRANT SELECT ON shiokmart.orders TO 'shiokmart_reader'@'%';
GRANT SELECT ON shiokmart.order_items TO 'shiokmart_reader'@'%';
GRANT SELECT ON shiokmart.refunds TO 'shiokmart_reader'@'%';
