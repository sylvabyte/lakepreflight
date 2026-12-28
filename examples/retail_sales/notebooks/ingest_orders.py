# Databricks notebook source
# MAGIC %md
# MAGIC # Ingest orders
# MAGIC
# MAGIC Reads one day of raw orders from the landing volume, drops rows that cannot be real
# MAGIC sales, and writes the rest to the silver volume. The `run_date` widget picks the day.

# COMMAND ----------

dbutils.widgets.text("run_date", "")
run_date = dbutils.widgets.get("run_date")
if not run_date:
    raise ValueError("Set the run_date widget to the day to ingest, such as 2026-12-01.")

LANDING = "/Volumes/retail/raw/landing/orders"
SILVER = "/Volumes/retail/silver/files/orders"

# COMMAND ----------

# Stop with a clear message when nothing has landed, instead of writing an empty day.
if not dbutils.fs.ls(LANDING):
    raise FileNotFoundError(f"No order files have landed in {LANDING}.")

# COMMAND ----------

from pyspark.sql import functions as F

# A fixed schema, so the columns never depend on what Spark guesses from the files.
SCHEMA = (
    "order_id string, store_id string, product string, quantity int, unit_price double, "
    "order_date string"
)
raw = spark.read.csv(LANDING, header=True, schema=SCHEMA)
orders = raw.where(F.col("order_date") == run_date).where(F.col("quantity") > 0)

# COMMAND ----------

orders.write.mode("overwrite").parquet(SILVER)
dbutils.notebook.exit(str(orders.count()))
