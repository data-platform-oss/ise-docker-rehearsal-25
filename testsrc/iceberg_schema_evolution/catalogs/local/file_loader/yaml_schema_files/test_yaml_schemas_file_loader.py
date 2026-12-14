from unittest.mock import patch

import pytest

from iceberg_schema_evolution.catalogs.local.file_loader.file_loader_models import LoadedDDLs
from iceberg_schema_evolution.catalogs.local.file_loader.yaml_schema_files.yaml_schemas_file_loader import (  # noqa: E501
    load_schemas_from_directory,
)


def test_load_schemas_happy_path(tmp_path):
    """
    Scenario: A valid Database YAML and a valid Table YAML exist.
    We force the loader to process the Database first.
    """
    # given
    input_dir = tmp_path / "inputs"
    input_dir.mkdir()

    db_yaml = """
    kind: Database
    database_name: marketing_db
    location: s3://bucket/marketing
    """

    table_yaml = """
    kind: Table
    database_name: marketing_db
    table_name: campaigns
    format: iceberg
    columns:
      - name: id
        type: int
      - name: name
        type: string
    """

    db_file = input_dir / "01_db.yaml"
    db_file.write_text(db_yaml)

    table_file = input_dir / "02_table.yaml"
    table_file.write_text(table_yaml)

    # when
    result: LoadedDDLs = load_schemas_from_directory(str(input_dir))

    # then
    # 1. Check Database Loaded
    assert "marketing_db" in result.databases
    db_obj = result.databases["marketing_db"]
    assert db_obj.identifier.db == "marketing_db"
    assert db_obj.file_info.file_path == db_file

    # 2. Check Table Loaded and Attached
    assert len(db_obj.tables) == 1
    table_obj = db_obj.tables[0]
    assert table_obj.identifier.table == "campaigns"
    assert table_obj.identifier.fully_qualified_name == "marketing_db.campaigns"
    assert table_obj.file_info.file_path == table_file


def test_load_schemas_validation_failure(tmp_path):
    """
    Scenario: A YAML file exists but violates the JSON Schema (e.g. missing 'kind').
    Expected: The real 'validate_yaml_schema' function raises an exception.
    """
    # given
    input_dir = tmp_path / "bad_inputs"
    input_dir.mkdir()

    invalid_yaml = """
    kind: Database
    # database_name is missing!
    location: s3://bucket
    """
    (input_dir / "bad.yaml").write_text(invalid_yaml)

    # when
    from jsonschema import ValidationError

    with pytest.raises(ValidationError) as excinfo:
        load_schemas_from_directory(str(input_dir))

    # then
    assert "'database_name' is a required property" in str(excinfo.value)


def test_load_schemas_robust_to_ordering(tmp_path):
    """
    Scenario: Both DB and Table files exist.
    The file system returns the Table file BEFORE the DB file.

    Expectation: Two-pass logic handles this correctly
    """
    # given
    input_dir = tmp_path / "race_inputs"
    input_dir.mkdir()
    db_yaml = "kind: Database\ndatabase_name: race_db"
    table_yaml = """
    kind: Table
    database_name: race_db
    table_name: racer
    format: iceberg
    columns: [{name: id, type: int}]
    """

    db_file = input_dir / "db.yaml"
    db_file.write_text(db_yaml)
    table_file = input_dir / "table.yaml"
    table_file.write_text(table_yaml)

    # when
    # Force "Bad" Order: Table first, then Database
    forced_order = [table_file, db_file]

    with patch("pathlib.Path.rglob", return_value=forced_order):
        result = load_schemas_from_directory(str(input_dir))

    # then
    # Verify everything loaded correctly despite the order
    assert "race_db" in result.databases
    assert len(result.databases["race_db"].tables) == 1
    assert result.databases["race_db"].tables[0].identifier.table == "racer"


def test_load_schemas_orphan_table_failure(tmp_path):
    """
    Scenario: Valid Table YAML exists, but the referenced Database YAML does not.
    """
    # given
    input_dir = tmp_path / "orphan_inputs"
    input_dir.mkdir()

    table_yaml = """
    kind: Table
    database_name: unknown_db
    table_name: ghost
    format: iceberg
    columns:
      - name: id
        type: int
    """
    (input_dir / "table.yaml").write_text(table_yaml)

    # when
    with pytest.raises(ValueError) as excinfo:
        load_schemas_from_directory(str(input_dir))

    # then
    assert "references unknown database 'unknown_db'" in str(excinfo.value)


def test_load_schemas_records_declared_table_properties(tmp_path):
    # given
    (tmp_path / "db.yaml").write_text("kind: Database\ndatabase_name: sales\n")
    (tmp_path / "orders.yaml").write_text(
        "kind: Table\ndatabase_name: sales\ntable_name: orders\nformat: iceberg\n"
        "columns:\n  - name: id\n    type: int\n"
        "properties:\n  format-version: 1\n  team: x\n"
    )

    # when
    result = load_schemas_from_directory(str(tmp_path))

    # then: values are normalised to strings, as Iceberg properties are
    assert result.databases["sales"].tables[0].declared_properties == {"format-version": "1", "team": "x"}
