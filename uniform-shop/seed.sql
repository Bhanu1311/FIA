-- Customers
INSERT INTO customers(name, email, phone, address) VALUES
 ('Alice Johnson','alice@example.com','5551112222','12 Maple St'),
 ('Bob Smith','bob@example.com','5553334444','34 Oak Ave'),
 ('Carol Lee','carol@example.com','5556667777','78 Pine Rd');

-- Suppliers
INSERT INTO suppliers(name, contact_person, phone, email, address) VALUES
 ('Uniform Co','Dana White','5551230000','dana@uniformco.com','1 Supply Park'),
 ('Stitch Masters','Evan Ross','5559870000','evan@stitchmasters.com','2 Tailor Lane');

-- Inventory Items (mix of sizes/categories with min_level)
INSERT INTO inventory_items(sku, item_name, category, use_case, supplier, size, on_hand, min_level, cost_price, selling_price, status) VALUES
 ('SKU-TS-001','School T-Shirt','Top','Primary School','Uniform Co','M', 25, 10, 5.00, 9.99, 'Active'),
 ('SKU-PT-001','School Pants','Bottom','Primary School','Uniform Co','30', 8, 10, 8.50, 14.99, 'Active'),
 ('SKU-SH-001','Sports Shorts','Bottom','Sports','Stitch Masters','L', 5, 5, 4.00, 7.99, 'Active'),
 ('SKU-JK-001','Winter Jacket','Outerwear','Secondary School','Stitch Masters','XL', 2, 3, 20.00, 34.99, 'Inactive');

-- Example sales order with lines
INSERT INTO sales_orders(order_no, customer_id, status, subtotal)
VALUES('SO-202401-00001', 1, 'Closed', 42.96);

INSERT INTO sales_order_lines(order_id, item_id, size, qty, unit_price, line_total)
VALUES
 (1, 1, 'M', 2, 9.99, 19.98),
 (1, 3, 'L', 1, 7.99, 7.99),
 (1, 2, '30', 1, 14.99, 14.99);

-- Reflect the example sale in stock movements and inventory (decrement)
INSERT INTO stock_movements(item_id, delta, reason, ref_id, note) VALUES
 (1, -2, 'SO_DISPATCH', 'SO-202401-00001', 'Seed example'),
 (3, -1, 'SO_DISPATCH', 'SO-202401-00001', 'Seed example'),
 (2, -1, 'SO_DISPATCH', 'SO-202401-00001', 'Seed example');

UPDATE inventory_items SET on_hand = on_hand - 2 WHERE id=1;
UPDATE inventory_items SET on_hand = on_hand - 1 WHERE id=3;
UPDATE inventory_items SET on_hand = on_hand - 1 WHERE id=2;

-- Additional seeded sales to enrich reports (≈55 orders over ~6 months)
-- Orders: SEED-00001 .. SEED-00055 with created_at spaced every 3 days
WITH RECURSIVE seq(x) AS (
  VALUES(1)
  UNION ALL
  SELECT x+1 FROM seq WHERE x < 55
)
INSERT INTO sales_orders(order_no, customer_id, status, subtotal, created_at)
SELECT 'SEED-'||printf('%05d', x) AS order_no,
       ((x-1) % 3) + 1 AS customer_id,
       'Closed' AS status,
       0 AS subtotal,
       datetime('now', '-'|| (x*3) ||' day') AS created_at
FROM seq;

-- One line per seeded order, rotating inventory items (ids 1..3)
WITH RECURSIVE seq(x) AS (
  VALUES(1)
  UNION ALL
  SELECT x+1 FROM seq WHERE x < 55
)
INSERT INTO sales_order_lines(order_id, item_id, size, qty, unit_price, line_total)
SELECT so.id,
       i.id,
       i.size,
       1 AS qty,
       i.selling_price,
       i.selling_price
FROM seq s
JOIN sales_orders so ON so.order_no = 'SEED-'||printf('%05d', s.x)
JOIN inventory_items i ON i.id = ((s.x-1) % 3) + 1;

-- Update subtotals for seeded orders based on line totals
UPDATE sales_orders
SET subtotal = (
  SELECT COALESCE(SUM(line_total),0) FROM sales_order_lines WHERE order_id = sales_orders.id
)
WHERE order_no LIKE 'SEED-%';
