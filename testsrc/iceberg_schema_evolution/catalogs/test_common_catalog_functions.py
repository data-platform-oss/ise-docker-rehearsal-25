import pytest

from iceberg_schema_evolution.catalogs.common_catalog_functions import extract_full_metadata
from iceberg_schema_evolution.catalogs.local.local_catalog import apply_ddl_locally
from iceberg_schema_evolution.models import IcebergIdentifier, IcebergSupportedObjectType


def test_extract_metadata_namespace(spark_session, source_ice_catalog, source_test_catalog_name, unique_db_name):
    """
    Scenario: A Namespace is created with custom properties.
    Goal: Verify extract_full_metadata correctly retrieves the properties and type.
    """
    catalog_name = source_test_catalog_name
    db_name = unique_db_name

    create_db_sql = (
        f"CREATE DATABASE IF NOT EXISTS {catalog_name}.{db_name} "
        f"WITH DBPROPERTIES ('team_owner'='data_eng', 'environment'='test')"
    )
    apply_ddl_locally(spark_session, create_db_sql)

    # Load the PyIceberg catalog with test overrides

    identifier = IcebergIdentifier(
        catalog=catalog_name, db=db_name, table=None, type=IcebergSupportedObjectType.NAMESPACE
    )

    # when
    metadata = extract_full_metadata(source_ice_catalog, identifier)

    # then
    assert metadata.resource_type == IcebergSupportedObjectType.NAMESPACE
    assert metadata.schema is None
    assert metadata.properties.get("location") is None

    assert metadata.properties.get("team_owner") == "data_eng"
    assert metadata.properties.get("environment") == "test"


def test_extract_metadata_table_complex(
    spark_session, source_ice_catalog, source_test_catalog_name, env_config, unique_db_name
):
    """
    Scenario: A Table is created with Schema, Partitions, Sort Order, and Properties.
    Goal: Verify extract_full_metadata captures ALL these aspects correctly.
    """
    catalog_name = source_test_catalog_name
    db_name = unique_db_name
    table_name = "complex_table"
    full_table_ref = f"{catalog_name}.{db_name}.{table_name}"

    # given: A database exists
    apply_ddl_locally(spark_session, f"CREATE DATABASE IF NOT EXISTS {catalog_name}.{db_name}")

    create_table_sql = f"""
    CREATE TABLE {full_table_ref} (
        id bigint,
        category string,
        ts timestamp
    )
    USING iceberg
    PARTITIONED BY (days(ts))
    TBLPROPERTIES ('table_owner'='api_team')
    """
    apply_ddl_locally(spark_session, create_table_sql)

    apply_sort_sql = f"ALTER TABLE {full_table_ref} WRITE ORDERED BY category DESC"
    apply_ddl_locally(spark_session, apply_sort_sql)

    # Load Catalog
    identifier = IcebergIdentifier(
        catalog=catalog_name, db=db_name, table=table_name, type=IcebergSupportedObjectType.TABLE
    )

    # when
    metadata = extract_full_metadata(source_ice_catalog, identifier)

    # then
    assert metadata.resource_type == IcebergSupportedObjectType.TABLE

    # 1. Check Schema
    schema_fields = {f.name: f.field_type for f in metadata.schema.fields}
    assert "id" in schema_fields
    assert "ts" in schema_fields

    # 2. Check Partitioning
    # PyIceberg string representation typically looks like:
    # [
    #   1000: ts_day: day(ts)
    # ]
    spec_str = str(metadata.partition_spec)
    assert "ts_day" in spec_str
    assert "day" in spec_str

    # 3. Check Sort Order
    assert len(metadata.sort_order.fields) == 1
    sort_field = metadata.sort_order.fields[0]

    # Verify direction
    assert str(sort_field.direction) == "DESC"

    # Verify column name by resolving the ID (2) against the Schema
    target_column_id = sort_field.source_id
    target_column_name = metadata.schema.find_field(target_column_id).name

    assert target_column_name == "category"

    # 4. Check Properties
    assert metadata.properties.get("table_owner") == "api_team"

    # 5. Catalog-managed properties (run-specific staging location, session user) are not user properties
    assert "location" not in metadata.properties
    assert "owner" not in metadata.properties


def test_extract_metadata_unsupported_type():
    """
    Scenario: The identifier has an invalid type (Unit test style).
    """
    # given
    mock_catalog = None  # Not used in the error branch

    identifier = IcebergIdentifier(
        catalog="cat",
        db="db",
        table="tbl",
        type="INVALID_TYPE",  # Forcing a string here to bypass Enum for the test
    )

    # when / then
    with pytest.raises(ValueError) as excinfo:
        extract_full_metadata(mock_catalog, identifier)

    assert "Unknown type" in str(excinfo.value)
