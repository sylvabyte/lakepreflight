# Databricks notebook source
# MAGIC %md
# MAGIC # Daily sales

# COMMAND ----------

dbutils.widgets.text("run_date", "")
run_date = dbutils.widgets.get("run_date")
api_key = dbutils.secrets.get("demo", "api_key")

# COMMAND ----------

from pyspark.sql import functions as F

orders = (
    spark.read.format("csv")
    .option("header", True)
    .option("inferSchema", True)
    .load("abfss://raw@acct.dfs.core.windows.net/orders")
)
orders.createOrReplaceTempView("orders")

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TEMP VIEW totals AS
# MAGIC SELECT store, SUM(qty * price) AS total FROM orders GROUP BY store

# COMMAND ----------


def shout(s):
    return s.upper()


shout_udf = F.udf(shout)
sales = (
    spark.table("totals")
    .withColumn("store", shout_udf("store"))
    .withColumn("run_date", F.lit(run_date))
)
display(sales)
sales.write.mode("overwrite").parquet("abfss://gold@acct.dfs.core.windows.net/daily_sales")
dbutils.notebook.exit("ok")
