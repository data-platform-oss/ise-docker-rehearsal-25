import pytest
import yaml

from iceberg_schema_evolution.catalogs.local.file_loader.yaml_schema_files.yaml_parse import (
    extract_iceberg_object_identifier,
    parse_yaml,
)
from iceberg_schema_evolution.models import IcebergSupportedObjectType


def test_parse_yaml_valid_content():
    # given
    raw_content = """
    kind: Database
    database_name: marketing_prod
    properties:
      owner: data_team
    """

    # when
    result = parse_yaml(raw_content)

    # then
    assert isinstance(result, dict)
    assert result["kind"] == "Database"
    assert result["database_name"] == "marketing_prod"
    assert result["properties"]["owner"] == "data_team"


def test_parse_yaml_empty_content():
    # given
    raw_content = ""

    # when
    result = parse_yaml(raw_content)

    # then
    assert result is None


def test_parse_yaml_malformed_content():
    # given
    raw_content = """
    kind: Table
    \tname: tab_character_is_illegal_in_yaml
    """

    # when/then
    with pytest.raises(yaml.YAMLError):
        parse_yaml(raw_content)


def test_extract_identifier_database():
    # given
    parsed_content = {"kind": "Database", "database_name": "marketing_prod", "location": "s3://bucket"}

    # when
    identifier = extract_iceberg_object_identifier(parsed_content)

    # then
    assert identifier.type == IcebergSupportedObjectType.NAMESPACE
    assert identifier.db == "marketing_prod"
    assert identifier.table is None  # Should be None for databases
    assert identifier.catalog is None


def test_extract_identifier_table():
    # given
    parsed_content = {"kind": "Table", "database_name": "marketing_prod", "table_name": "clicks", "format": "iceberg"}

    # when
    identifier = extract_iceberg_object_identifier(parsed_content)

    # then
    assert identifier.type == IcebergSupportedObjectType.TABLE
    assert identifier.db == "marketing_prod"
    assert identifier.table == "clicks"
    assert identifier.catalog is None


def test_extract_identifier_case_insensitivity():
    # given
    parsed_content = {"kind": "database", "database_name": "marketing_prod"}

    # when
    identifier = extract_iceberg_object_identifier(parsed_content)

    # then
    assert identifier.type == IcebergSupportedObjectType.NAMESPACE
    assert identifier.db == "marketing_prod"


def test_extract_identifier_unsupported_kind():
    # given
    parsed_content = {"kind": "View", "name": "my_view"}

    # when/then
    with pytest.raises(ValueError) as excinfo:
        extract_iceberg_object_identifier(parsed_content)

    assert "Unsupported object type: View" in str(excinfo.value)


def test_extract_identifier_missing_kind_key():
    # given
    parsed_content = {"database_name": "marketing_prod"}

    # when/then
    with pytest.raises(ValueError):
        extract_iceberg_object_identifier(parsed_content)
