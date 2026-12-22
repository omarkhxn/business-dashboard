-- Eight everyday business questions, answered in SQL on the same made up shop.
-- Runs in DuckDB, from the main folder of this project.
CREATE OR REPLACE VIEW sales AS SELECT * FROM read_csv('examples/shop_sales.csv');

-- 1. How much did we sell, and how many orders?
SELECT SUM("Total") AS total_sales, COUNT(*) AS orders, ROUND(AVG("Total"), 2) AS average_order
FROM sales;

-- 2. Which month was best?
SELECT strftime("Date", '%Y-%m') AS month, SUM("Total") AS total_sales
FROM sales
GROUP BY month
ORDER BY total_sales DESC
LIMIT 1;

-- 3. What are the top 3 products?
SELECT "Product", SUM("Total") AS total_sales
FROM sales
GROUP BY "Product"
ORDER BY total_sales DESC
LIMIT 3;

-- 4. Which store sells the most?
SELECT "Store", SUM("Total") AS total_sales, COUNT(*) AS orders
FROM sales
GROUP BY "Store"
ORDER BY total_sales DESC;

-- 5. What share of sales comes from each category?
SELECT "Category", ROUND(100.0 * SUM("Total") / (SELECT SUM("Total") FROM sales)) AS percent_of_sales
FROM sales
GROUP BY "Category"
ORDER BY percent_of_sales DESC;

-- 6. How did each month compare with the month before?
WITH months AS (
    SELECT strftime("Date", '%Y-%m') AS month, SUM("Total") AS total_sales
    FROM sales
    GROUP BY month
)
SELECT month, total_sales,
       ROUND(100.0 * (total_sales - LAG(total_sales) OVER (ORDER BY month)) / LAG(total_sales) OVER (ORDER BY month)) AS percent_change
FROM months
ORDER BY month;

-- 7. Which card and PayPal orders are missing from the bank? (the File Matcher does this with a button)
SELECT s."Order ID", s."Total"
FROM read_csv('examples/card_sales.csv') AS s
LEFT JOIN read_csv('examples/bank_payments.csv') AS b ON s."Order ID" = b."Reference"
WHERE b."Reference" IS NULL
ORDER BY s."Order ID";

-- 8. Are there any duplicate orders?
SELECT "Order ID", COUNT(*) AS times
FROM sales
GROUP BY "Order ID"
HAVING COUNT(*) > 1;
