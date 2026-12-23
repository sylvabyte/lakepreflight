# Databricks notebook source
# MAGIC %md
# MAGIC # Weekly revenue by store
# MAGIC Invented data, used by LakePreflight's own tests.

# COMMAND ----------

dbutils.widgets.text("week", "2026-W01", "Week")
dbutils.widgets.dropdown("currency", "EUR", ["EUR", "USD"], "Currency")
week = dbutils.widgets.get("week")
token = dbutils.secrets.get("shop", "token")

# COMMAND ----------

orders = (
    spark.read.option("header", True)
    .option("inferSchema", True)
    .csv("abfss://landing@shopdata.dfs.core.windows.net/orders.csv")
)
orders.createOrReplaceTempView("orders")

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TEMP VIEW revenue AS
# MAGIC SELECT store, ROUND(SUM(qty * price), 2) AS revenue
# MAGIC FROM orders
# MAGIC GROUP BY store;
# MAGIC
# MAGIC SELECT COUNT(*) AS stores, :currency AS currency FROM revenue

# COMMAND ----------

from pyspark.sql import functions as F
from pyspark.sql.types import StringType


@F.udf(StringType())
def store_label(store):
    return store.title() + " store"


report = (
    spark.table("revenue").withColumn("label", store_label("store")).withColumn("week", F.lit(week))
)
display(report)
report.write.mode("overwrite").parquet("abfss://reports@shopdata.dfs.core.windows.net/weekly")

# COMMAND ----------

import json

summary = _sqldf.collect()[0]
dbutils.notebook.exit(json.dumps({"stores": summary.stores, "currency": summary.currency}))
print("never printed")
