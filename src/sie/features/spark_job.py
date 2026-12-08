"""Offline features with PySpark: the job that would run on Databricks over the events and accounts tables.

``compute`` takes Spark DataFrames and returns one row per customer with every column in ``schema.FEATURES``.
``main`` is the job entrypoint: parquet in, parquet out (``python -m sie.features.spark_job <in> <out>``).
"""

from __future__ import annotations

import sys

import pandas as pd
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from .schema import FEATURES, MARKETS, REASONS


def session(app: str = "sie-features") -> SparkSession:
    s = (
        SparkSession.builder.master("local[2]")
        .appName(app)
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    s.sparkContext.setLogLevel("ERROR")
    return s


def compute(events: DataFrame, accounts: DataFrame) -> DataFrame:
    cancels = events.where(F.col("event") == "cancelled").select(
        "customer_id", F.col("week").alias("cancel_week"), F.col("value").cast("int").alias("reason_idx")
    )
    acc = accounts.join(cancels, "customer_id", "left").withColumn("end", F.coalesce(F.col("cancel_week"), F.lit(0)))
    ev = events.join(acc.select("customer_id", "end"), "customer_id").withColumn("rel", F.col("end") - F.col("week"))

    def count(event: str, within: int) -> F.Column:
        return F.sum(F.when((F.col("event") == event) & (F.col("rel") >= 1) & (F.col("rel") <= within), 1).otherwise(0))

    disc_weeks = ev.where(F.col("event") == "discount_offered").select("customer_id", "week").distinct()
    ordered_in_disc = (
        ev.where(F.col("event") == "ordered").join(disc_weeks, ["customer_id", "week"]).groupBy("customer_id").agg(F.count("*").alias("disc_orders"))
    )
    agg = ev.groupBy("customer_id").agg(
        count("ordered", 8).alias("orders_8w"),
        count("skipped", 8).alias("skips_8w"),
        count("ordered", 12).alias("orders_12w"),
        count("discount_offered", 12).alias("discount_weeks_12w"),
        count("support_contact", 8).alias("support_contacts_8w"),
        count("payment_failed", 12).alias("payment_failures_12w"),
        F.avg(F.when(F.col("event") == "rated", F.col("value"))).alias("avg_rating"),
        F.sum(F.when(F.col("event") == "rated", 1).otherwise(0)).alias("n_ratings"),
        F.max(F.when(F.col("event") == "ordered", F.col("week"))).alias("last_order_week"),
        F.min(F.when(F.col("event").isin("ordered", "skipped"), F.col("week"))).alias("first_week"),
    )
    links = []
    for col, name in (("address_hash", "n_same_address"), ("card_hash", "n_same_card"), ("device_hash", "n_same_device")):
        links.append(accounts.groupBy(col).agg(F.count("*").alias(name)))
    out = acc
    for col, t in zip(("address_hash", "card_hash", "device_hash"), links, strict=True):
        out = out.join(t, col, "left")
    out = (
        out.join(agg, "customer_id", "left")
        .join(ordered_in_disc, "customer_id", "left")
        .fillna(
            0, subset=["orders_8w", "skips_8w", "orders_12w", "discount_weeks_12w", "support_contacts_8w", "payment_failures_12w", "n_ratings", "disc_orders"]
        )
    )
    out = (
        out.withColumn("lapsed", F.col("lapsed").cast("double"))
        .withColumn("tenure_weeks", (F.col("end") - F.col("signup_week")).cast("double"))
        .withColumn("weeks_since_cancel", (-F.coalesce(F.col("cancel_week"), F.lit(0))).cast("double"))
        .withColumn(
            "skip_streak",
            F.when(F.col("last_order_week").isNull(), F.col("end") - F.coalesce(F.col("first_week"), F.col("end")))
            .otherwise(F.col("end") - 1 - F.col("last_order_week"))
            .cast("double"),
        )
        .withColumn("discount_redemption_rate", F.when(F.col("discount_weeks_12w") > 0, F.col("disc_orders") / F.col("discount_weeks_12w")).otherwise(0.0))
        .withColumn("avg_rating", F.coalesce(F.col("avg_rating"), F.lit(0.0)))
        .withColumn("marketing_optout", F.col("marketing_optout").cast("double"))
        .withColumn("price_rise_this_week", F.col("price_rise_this_week").cast("double"))
        .withColumn("account_age_weeks", (-F.col("signup_week")).cast("double"))
    )
    for m in MARKETS:
        out = out.withColumn(f"market_{m}", (F.col("market") == m).cast("double"))
    for i, r in enumerate(REASONS):
        out = out.withColumn(f"reason_{r}", (F.coalesce(F.col("reason_idx"), F.lit(-1)) == i).cast("double"))
    return out.select("customer_id", *[F.col(f).cast("double").alias(f) for f in FEATURES])


def compute_pandas(spark: SparkSession, events: pd.DataFrame, accounts: pd.DataFrame) -> pd.DataFrame:
    df = compute(spark.createDataFrame(events), spark.createDataFrame(accounts)).toPandas()
    return df.set_index("customer_id").loc[accounts["customer_id"]]


def _read(spark: SparkSession, src: str):
    return spark.read.parquet(src) if "/" in src else spark.table(src)


def main(argv: list[str] | None = None) -> int:
    """``--events``/``--accounts``/``--out`` take a parquet path (contains "/") or a Unity Catalog table name."""
    import argparse

    ap = argparse.ArgumentParser(prog="sie-features")
    ap.add_argument("--events", required=True)
    ap.add_argument("--accounts", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    spark = session() if "/" in a.out else SparkSession.builder.getOrCreate()
    out = compute(_read(spark, a.events), _read(spark, a.accounts))
    if "/" in a.out:
        out.write.mode("overwrite").parquet(a.out)
    else:
        out.write.mode("overwrite").saveAsTable(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
