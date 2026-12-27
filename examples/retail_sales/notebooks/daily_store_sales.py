# Databricks notebook source
# MAGIC %md
# MAGIC # Daily store sales
# MAGIC
# MAGIC Adds up one day's silver orders into revenue per store and writes it to the gold
# MAGIC volume. Run it after `ingest_orders` with the same `run_date`.

# COMMAND ----------

dbutils.widgets.text("run_date", "")
run_date = dbutils.widgets.get("run_date")
if not run_date:
    raise ValueError("Set the run_date widget to the day to add up, such as 2026-12-01.")

SILVER = "/Volumes/retail/silver/files/orders"
STORES = "/Volumes/retail/raw/reference/stores.csv"
GOLD = "/Volumes/retail/gold/files/daily_store_sales"

# COMMAND ----------

spark.read.parquet(SILVER).createOrReplaceTempView("orders")
stores = spark.read.csv(
    STORES, header=True, schema="store_id string, store_name string, region string"
)
stores.createOrReplaceTempView("stores")

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT
# MAGIC   s.store_id,
# MAGIC   s.store_name,
# MAGIC   s.region,
# MAGIC   COUNT(*) AS orders,
# MAGIC   ROUND(SUM(o.quantity * o.unit_price), 2) AS revenue
# MAGIC FROM orders AS o
# MAGIC JOIN stores AS s ON o.store_id = s.store_id
# MAGIC WHERE o.order_date = :run_date
# MAGIC GROUP BY s.store_id, s.store_name, s.region

# COMMAND ----------

import json

from pyspark.sql import functions as F

# The %sql cell above leaves its result in _sqldf.
daily_sales = _sqldf
daily_sales.write.mode("overwrite").parquet(GOLD)

total = daily_sales.agg(F.round(F.sum("revenue"), 2).alias("total")).first().total
summary = {"run_date": run_date, "stores": daily_sales.count(), "revenue": total}
dbutils.notebook.exit(json.dumps(summary))
