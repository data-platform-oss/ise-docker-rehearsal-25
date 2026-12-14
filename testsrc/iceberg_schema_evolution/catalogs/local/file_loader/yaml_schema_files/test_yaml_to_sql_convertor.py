import pytest
import yaml

from iceberg_schema_evolution.catalogs.local.file_loader.yaml_schema_files.yaml_to_sql_convertor import (
    convert,
)
from iceberg_schema_evolution.models import IcebergSupportedObjectType


def _normalize_sql(sql: str) -> str:
    """
    Helper to normalize SQL strings for comparison.
    Removes newlines and collapses multiple spaces into a single space.
    """
    return " ".join(sql.split())


def test_convert_namespace_minimal():
    # given: A minimal database definition in YAML
    yaml_str = """
    database_name: marketing_prod
    """
    yaml_content = yaml.safe_load(yaml_str)

    # when: Converted to SQL
    result = convert(yaml_content, IcebergSupportedObjectType.NAMESPACE)

    # then: It generates a simple CREATE DATABASE statement
    expected = "CREATE DATABASE marketing_prod ;"
    assert _normalize_sql(result) == _normalize_sql(expected)


def test_convert_namespace_full_options():
    # given: A comprehensive database definition
    yaml_str = """
    database_name: marketing_prod
    comment: "Primary marketing data"
    location: "s3://my-datalake/marketing.db"
    properties:
      owner: data_team
      cost_center: "1234"
    """
    yaml_content = yaml.safe_load(yaml_str)

    # when
    result = convert(yaml_content, IcebergSupportedObjectType.NAMESPACE)

    # then: All clauses (COMMENT, LOCATION, DBPROPERTIES) are present
    expected = """
               CREATE
               DATABASE marketing_prod
        COMMENT 'Primary marketing data'
        LOCATION 's3://my-datalake/marketing.db'
        WITH DBPROPERTIES (
            'owner' = 'data_team',
            'cost_center' = '1234'
        ) ; \
               """
    assert _normalize_sql(result) == _normalize_sql(expected)


def test_convert_table_minimal():
    # given: Minimal table definition
    yaml_str = """
    database_name: marketing
    table_name: clicks
    format: iceberg
    columns:
      - name: id
        type: int
    """
    yaml_content = yaml.safe_load(yaml_str)

    # when
    result = convert(yaml_content, IcebergSupportedObjectType.TABLE)

    # then
    expected = "CREATE TABLE marketing.clicks ( id int ) USING iceberg ;"
    assert _normalize_sql(result) == _normalize_sql(expected)


def test_convert_table_complex_columns():
    # given: Columns with nullability checks and comments
    yaml_str = """
    database_name: marketing
    table_name: users
    format: iceberg
    columns:
      - name: user_id
        type: bigint
        nullable: false
        comment: "PK"
      - name: email
        type: string
        # nullable defaults to true/undefined in Jinja if omitted
      - name: age
        type: int
        comment: "User age"
    """
    yaml_content = yaml.safe_load(yaml_str)

    # when
    result = convert(yaml_content, IcebergSupportedObjectType.TABLE)

    # then: Verify NOT NULL and COMMENT placement
    expected_cols = "( user_id bigint NOT NULL COMMENT 'PK', email string, age int COMMENT 'User age' )"
    assert _normalize_sql(expected_cols) in _normalize_sql(result)


def test_convert_table_partitioning_and_sorting():
    # given: Table with partitioning and sort order lists
    yaml_str = """
    database_name: marketing
    table_name: events
    format: iceberg
    columns:
      - name: ts
        type: timestamp
      - name: id
        type: int
    partitioning:
      - days(ts)
      - bucket(16, id)
    sort_order:
      - ts DESC
      - id ASC
    """
    yaml_content = yaml.safe_load(yaml_str)

    # when
    result = convert(yaml_content, IcebergSupportedObjectType.TABLE)

    # then: Clauses are generated correctly
    normalized_result = _normalize_sql(result)
    assert "PARTITIONED BY ( days(ts), bucket(16, id) )" in normalized_result
    assert "WRITE ORDERED BY ( ts DESC, id ASC )" in normalized_result


def test_convert_table_properties_and_comment():
    # given: Table properties and table-level comment
    yaml_str = """
    database_name: marketing
    table_name: events
    format: iceberg
    comment: "All raw events"
    columns:
      - name: id
        type: int
    properties:
      write.format.default: parquet
      history.expire.max-snapshot-age-ms: "86400000"
    """
    yaml_content = yaml.safe_load(yaml_str)

    # when
    result = convert(yaml_content, IcebergSupportedObjectType.TABLE)

    # then
    normalized = _normalize_sql(result)
    assert "COMMENT 'All raw events'" in normalized
    assert (
        "TBLPROPERTIES ( 'write.format.default' = 'parquet', 'history.expire.max-snapshot-age-ms' = '86400000' )"
        in normalized
    )


def test_convert_unsupported_type():
    # given: An invalid object type passed to the function
    # Note: dict input is irrelevant here as it fails before reading it
    yaml_content = {}

    # when/then
    with pytest.raises(ValueError) as excinfo:
        # Passing a string or invalid Enum value to trigger the default case
        convert(yaml_content, "UNKNOWN_TYPE")

    assert "Unsupported object type" in str(excinfo.value)
