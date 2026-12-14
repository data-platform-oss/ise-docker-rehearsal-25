from pyiceberg.catalog import Catalog, load_catalog


def load_target_catalog(catalog_name: str, props: dict[str, str]) -> Catalog:
    """Loads the target Iceberg catalog using PyIceberg"""
    return load_catalog(catalog_name, **props)


def build_catalog_props_from_jdbc_related_args(args) -> dict[str, str]:
    iceberg_properties = {
        "type": "sql",
        "uri": args.uri,
        "warehouse": args.warehouse,
        # JDBC Credentials
        "jdbc.user": args.db_user,
        "jdbc.password": args.db_password,
        # MinIO / S3 Configuration
        "s3.endpoint": args.s3_endpoint,
        "s3.access-key-id": args.s3_access_key,
        "s3.secret-access-key": args.s3_secret_key,
        "s3.region": args.s3_region,
        # Critical for MinIO compatibility
        "s3.path-style-access": "true",
        # Explicitly tell PyIceberg to use S3FileIO
        "io-impl": "org.apache.iceberg.aws.s3.S3FileIO",
    }
    return iceberg_properties
