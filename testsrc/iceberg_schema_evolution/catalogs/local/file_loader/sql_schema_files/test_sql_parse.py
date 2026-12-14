import pytest

from iceberg_schema_evolution.catalogs.local.file_loader.sql_schema_files.sql_parse import (
    _split_namespace_properties,
    extract_declared_properties,
    extract_iceberg_object_identifier,
)
from iceberg_schema_evolution.models import IcebergIdentifier, IcebergSupportedObjectType


def test_extract_iceberg_object_identifier_db_if_not_exists():
    # given
    sql = """
          CREATE
          DATABASE IF NOT EXISTS marketing_prod_db
    COMMENT 'Primary container for all marketing clickstream and campaign data.'; \
          """
    # when
    result: IcebergIdentifier = extract_iceberg_object_identifier(sql)
    # then
    assert result == IcebergIdentifier(None, "marketing_prod_db", None, IcebergSupportedObjectType.NAMESPACE)


def test_extract_iceberg_object_identifier_db_with_comment():
    # given
    sql = """
          CREATE
          DATABASE marketing_prod_db COMMENT 'Primary container for all marketing clickstream and campaign data.'; \
          """
    # when
    result: IcebergIdentifier = extract_iceberg_object_identifier(sql)
    # then
    assert result == IcebergIdentifier(None, "marketing_prod_db", None, IcebergSupportedObjectType.NAMESPACE)


def test_extract_iceberg_object_identifier_db():
    # given
    sql = """
          CREATE
          DATABASE marketing_prod_db; \
          """
    # when
    result: IcebergIdentifier = extract_iceberg_object_identifier(sql)
    # then
    assert result == IcebergIdentifier(None, "marketing_prod_db", None, IcebergSupportedObjectType.NAMESPACE)


def test_extract_iceberg_object_identifier_db_with_catalog():
    # given
    sql = """
          CREATE
          DATABASE my_catalog.marketing_prod_db; \
          """
    # when
    result: IcebergIdentifier = extract_iceberg_object_identifier(sql)
    # then
    assert result == IcebergIdentifier("my_catalog", "marketing_prod_db", None, IcebergSupportedObjectType.NAMESPACE)


def test_extract_iceberg_object_identifier_db_location():
    # given
    sql = """
          CREATE
          DATABASE IF NOT EXISTS marketing_prod_db
    LOCATION 's3://my-datalake-bucket/warehouse/marketing_prod.db'; \
          """
    # when
    result: IcebergIdentifier = extract_iceberg_object_identifier(sql)
    # then
    assert result == IcebergIdentifier(None, "marketing_prod_db", None, IcebergSupportedObjectType.NAMESPACE)


def test_extract_iceberg_object_identifier_db_with_dbproperties():
    # given
    sql = """
          CREATE
          DATABASE marketing_prod_db
    WITH DBPROPERTIES (
        'environment' = 'production',
        'cost_center' = 'mkt_101',
        'creation_date' = '2023-10-27'
    ); \
          """
    # when
    result: IcebergIdentifier = extract_iceberg_object_identifier(sql)
    # then
    assert result == IcebergIdentifier(None, "marketing_prod_db", None, IcebergSupportedObjectType.NAMESPACE)


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE DATABASE cat.sales WITH PROPERTIES ('k'='v')",
        "create schema if not exists cat.sales comment 'c' location 's3://b/sales.db' with dbproperties ('k'='v');",
        # the clause may come before COMMENT/LOCATION, and contain comments, quotes and parentheses
        """CREATE DATABASE cat.sales
           WITH DBPROPERTIES ( -- note (with a paren
             'k' = 'v (1)', 'it''s' = ')', team.name = 'x'
           )
           LOCATION 's3://b/sales.db'""",
    ],
)
def test_extract_iceberg_object_identifier_db_property_clause_variants(sql):
    assert extract_iceberg_object_identifier(sql) == IcebergIdentifier(
        "cat", "sales", None, IcebergSupportedObjectType.NAMESPACE
    )


def test_split_namespace_properties_returns_declared_properties():
    # given
    sql = (
        "CREATE DATABASE sales COMMENT 'c' WITH DBPROPERTIES ('k'='v (1)', team.name = 'x', 'n' = 1) LOCATION 's3://b'"
    )

    # when
    remaining, props = _split_namespace_properties(sql)

    # then
    assert props == {"k": "v (1)", "team.name": "x", "n": "1"}
    assert "DBPROPERTIES" not in remaining
    assert "LOCATION 's3://b'" in remaining


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TABLE sales.orders (id INT) USING iceberg TBLPROPERTIES ('k'='v')",
        "CREATE DATABASE sales COMMENT 'with dbproperties (x)'",
    ],
)
def test_split_namespace_properties_leaves_other_statements_unchanged(sql):
    assert _split_namespace_properties(sql) == (sql, {})


@pytest.mark.parametrize("prop", ["owner", "OWNER", "exists"])
def test_extract_iceberg_object_identifier_db_reserved_dbproperties_are_rejected(prop):
    # given
    sql = f"CREATE DATABASE cat.sales WITH DBPROPERTIES ('{prop}'='x', 'custom'='y')"

    # then
    with pytest.raises(ValueError, match=rf"Database cat\.sales: DBPROPERTIES \['{prop}'\] are reserved"):
        extract_iceberg_object_identifier(sql)


@pytest.mark.parametrize(
    ("sql", "match"),
    [
        ("CREATE DATABASE sales WITH DBPROPERTIES ('k'='v'", "Unbalanced parentheses in WITH DBPROPERTIES"),
        ("CREATE DATABASE sales WITH PROPERTIES ('k' 'v')", r"Invalid WITH PROPERTIES clause"),
    ],
)
def test_extract_iceberg_object_identifier_db_malformed_property_clause(sql, match):
    with pytest.raises(ValueError, match=match):
        extract_iceberg_object_identifier(sql)


def test_extract_iceberg_object_identifier_table_simple():
    # given
    sql = "CREATE TABLE user_clickstream;"

    # when
    result = extract_iceberg_object_identifier(sql)

    # then
    assert result == IcebergIdentifier(
        None,
        None,  # type: ignore
        "user_clickstream",
        IcebergSupportedObjectType.TABLE,
    )


def test_extract_iceberg_object_identifier_table_with_schema():
    # given
    sql = """
          CREATE TABLE marketing_prod_db.campaign_analytics
          (
              campaign_id INT,
              revenue     DECIMAL(10, 2)
          ); \
          """

    # when
    result = extract_iceberg_object_identifier(sql)

    # then
    assert result == IcebergIdentifier(
        None, "marketing_prod_db", "campaign_analytics", IcebergSupportedObjectType.TABLE
    )


def test_extract_iceberg_object_identifier_table_with_catalog():
    # given
    sql = "CREATE TABLE my_iceberg_catalog.marketing_prod_db.customer_profiles;"

    # when
    result = extract_iceberg_object_identifier(sql)

    # then
    assert result == IcebergIdentifier(
        "my_iceberg_catalog", "marketing_prod_db", "customer_profiles", IcebergSupportedObjectType.TABLE
    )


def test_extract_iceberg_object_identifier_table_if_not_exists():
    # given
    sql = "CREATE TABLE IF NOT EXISTS marketing_prod_db.daily_metrics (id INT, value STRING);"

    # when
    result = extract_iceberg_object_identifier(sql)

    # then
    assert result == IcebergIdentifier(None, "marketing_prod_db", "daily_metrics", IcebergSupportedObjectType.TABLE)


def test_extract_iceberg_object_identifier_table_complex_partitioned():
    # given: A complex definition with partitioning, comments, and properties
    sql = """
          CREATE TABLE glue_catalog.marketing.ad_impressions
          (
              impression_id STRING,
              ad_id         INT,
              impression_ts TIMESTAMP
          ) USING iceberg
    PARTITIONED BY (days(impression_ts))
    COMMENT 'Daily partitioned ad impressions'
    TBLPROPERTIES ('write.format.default'='parquet'); \
          """

    # when
    result = extract_iceberg_object_identifier(sql)

    # then
    assert result == IcebergIdentifier("glue_catalog", "marketing", "ad_impressions", IcebergSupportedObjectType.TABLE)


def test_extract_iceberg_object_identifier_table_location_is_rejected():
    # given: a table-level LOCATION, which the tool cannot honour on the target
    sql = """
    CREATE EXTERNAL TABLE marketing_prod_db.legacy_data (
        id INT
    )
    LOCATION 's3://bucket/path/to/data';
    """

    # then
    with pytest.raises(ValueError, match=r"marketing_prod_db\.legacy_data: LOCATION is not supported on CREATE TABLE"):
        extract_iceberg_object_identifier(sql)


@pytest.mark.parametrize("prop", ["location", "owner", "OWNER"])
def test_extract_iceberg_object_identifier_table_reserved_tblproperties_are_rejected(prop):
    # given
    sql = f"CREATE TABLE sales.orders (id INT) USING iceberg TBLPROPERTIES ('{prop}'='x', 'custom'='y')"

    # then
    with pytest.raises(ValueError, match=rf"sales\.orders: TBLPROPERTIES \['{prop}'\] are reserved"):
        extract_iceberg_object_identifier(sql)


def test_extract_iceberg_object_identifier_unsupported_type():
    # given: A valid CREATE statement that IS parsed as exp.Create,
    # but has a kind (VIEW) that the current impl doesn't handle.
    sql = "CREATE VIEW marketing_prod_db.my_view AS SELECT * FROM source"

    # then: Expect ValueError from the "case _:" block
    with pytest.raises(ValueError) as excinfo:
        extract_iceberg_object_identifier(sql)

    # This assertion will now pass because it hits the match/case block
    assert "Unsupported object type" in str(excinfo.value)


def test_extract_iceberg_object_identifier_invalid_sql():
    # given: Malformed SQL (CREATE without a target)
    sql = "CREATE;"

    # then: Expect ValueError or sqlglot.errors.ParseError
    # Note: simple "CREATE;" often parses as a Command, triggering your first check
    with pytest.raises(ValueError) as excinfo:
        extract_iceberg_object_identifier(sql)

    assert "Not a CREATE statement" in str(excinfo.value)


def test_extract_declared_properties_returns_tblproperties_only():
    # given
    sql = (
        "CREATE TABLE sales.orders (id INT) USING iceberg PARTITIONED BY (id) COMMENT 'c' "
        "TBLPROPERTIES ('format-version'='1', 'write.parquet.compression-codec'='snappy')"
    )

    # then: USING / COMMENT / PARTITIONED BY are not key/value properties
    assert extract_declared_properties(sql) == {"format-version": "1", "write.parquet.compression-codec": "snappy"}


def test_extract_declared_properties_none():
    assert extract_declared_properties("CREATE TABLE sales.orders (id INT) USING iceberg") == {}


def test_extract_declared_properties_unquoted_keys_and_boolean_values():
    # given: Spark accepts unquoted dotted keys and boolean/numeric literals as values
    sql = (
        "CREATE TABLE sales.orders (id INT) USING iceberg TBLPROPERTIES (write.format.default = 'orc', a = true, b = 2)"
    )

    # then: they are read as the strings Spark stores
    assert extract_declared_properties(sql) == {"write.format.default": "orc", "a": "true", "b": "2"}
