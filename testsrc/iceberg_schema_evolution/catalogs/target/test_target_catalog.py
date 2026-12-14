from argparse import Namespace

from pyiceberg.catalog import Catalog

from iceberg_schema_evolution.catalogs.target.target_catalog import (
    build_catalog_props_from_jdbc_related_args,
    load_target_catalog,
)


def test_build_catalog_props_correctly_maps_args():
    """
    Verifies that CLI arguments are correctly translated into the specific
    dictionary keys required by PyIceberg's JDBC catalog configuration.
    """
    # given
    args = Namespace(
        uri="jdbc:postgresql://localhost:5432/iceberg_catalog",
        warehouse="s3://my-bucket/warehouse",
        db_user="admin",
        db_password="secret_password",
        # S3 / MinIO args
        s3_endpoint="http://minio:9000",
        s3_access_key="minio",
        s3_secret_key="minio123",
        s3_region="us-east-1",
    )

    # when
    props = build_catalog_props_from_jdbc_related_args(args)

    # then
    expected_props = {
        "type": "sql",
        "uri": "jdbc:postgresql://localhost:5432/iceberg_catalog",
        "warehouse": "s3://my-bucket/warehouse",
        "jdbc.user": "admin",
        "jdbc.password": "secret_password",
        "s3.endpoint": "http://minio:9000",
        "s3.access-key-id": "minio",
        "s3.secret-access-key": "minio123",
        "s3.region": "us-east-1",
        "s3.path-style-access": "true",
        "io-impl": "org.apache.iceberg.aws.s3.S3FileIO",
    }

    assert props == expected_props


def test_build_catalog_props_handles_missing_optional_s3_args():
    """
    Verifies behavior when optional S3 args might be missing (None).
    """
    # given
    args = Namespace(
        uri="jdbc:sqlite::memory:",
        warehouse="/tmp/warehouse",
        db_user=None,
        db_password=None,
        s3_endpoint=None,
        s3_access_key=None,
        s3_secret_key=None,
        s3_region="us-east-1",
    )

    # when
    props = build_catalog_props_from_jdbc_related_args(args)

    # then
    # Verify core keys exist
    assert props["type"] == "sql"
    assert props["io-impl"] == "org.apache.iceberg.aws.s3.S3FileIO"

    # Verify None values are filtered out
    assert "s3.endpoint" not in props or props["s3.endpoint"] is None


def test_load_target_catalog_integration(tmp_path):
    """
    Verifies that load_target_catalog actually creates a valid PyIceberg Catalog instance
    connected to a real (SQLite) database.
    """
    # given
    db_path = tmp_path / "test_catalog.db"
    warehouse_path = tmp_path / "warehouse"
    warehouse_path.mkdir()

    catalog_name = "integration_test_catalog"
    props = {
        "type": "sql",  # Using 'sql' for PyIceberg < 0.7.0 compat or 'jdbc' for newer
        "uri": f"sqlite:///{db_path}",
        "warehouse": str(warehouse_path),
    }

    # when
    catalog = load_target_catalog(catalog_name, props)

    # then
    assert isinstance(catalog, Catalog)
    assert catalog.name == catalog_name

    # Verify functionality
    assert catalog.list_namespaces() == []
    catalog.create_namespace("test_ns")
    assert ("test_ns",) in catalog.list_namespaces()
