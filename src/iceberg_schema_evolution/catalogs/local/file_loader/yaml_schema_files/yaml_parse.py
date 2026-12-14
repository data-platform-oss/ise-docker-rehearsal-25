import yaml

from iceberg_schema_evolution.models import IcebergIdentifier, IcebergSupportedObjectType


def parse_yaml(raw_content: str) -> dict:
    return yaml.safe_load(raw_content)


def extract_iceberg_object_identifier(parsed_yaml_content: dict) -> IcebergIdentifier:
    kind = parsed_yaml_content.get("kind")

    if not kind:
        raise ValueError(f"Unsupported object type: {kind} in DDL:\n {parsed_yaml_content}")

    match kind.upper():
        case "DATABASE":
            return IcebergIdentifier(
                None, parsed_yaml_content.get("database_name"), None, IcebergSupportedObjectType.NAMESPACE
            )
        case "TABLE":
            return IcebergIdentifier(
                None,
                parsed_yaml_content.get("database_name"),
                parsed_yaml_content.get("table_name"),
                IcebergSupportedObjectType.TABLE,
            )
        case _:
            raise ValueError(f"Unsupported object type: {kind} in DDL:\n {parsed_yaml_content}")
