import logging

import pytest
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.transforms import DayTransform
from pyiceberg.types import IntegerType, LongType, NestedField, StringType, TimestampType

from iceberg_schema_evolution.plan.apply.table_apply import apply_diff_to_table
from iceberg_schema_evolution.plan.diff.table_diff import SchemaDiff, TableDiff


def create_target_table(catalog, db, table_name, schema, properties=None):
    """Helper to create a fresh table in the target catalog."""
    catalog.create_namespace(db)
    return catalog.create_table(identifier=f"{db}.{table_name}", schema=schema, properties=properties or {})


def test_apply_schema_changes_add_drop_alter(target_ice_catalog, unique_db_name):
    """
    Scenario:
    1. Add a new column 'email'.
    2. Drop an existing column 'temp_col'.
    3. Promote 'count' from Integer to Long (Type Evolution).
    4. Update doc string for 'id'.
    """
    # given
    table_name = "schema_test"
    initial_schema = Schema(
        NestedField(1, "id", IntegerType(), doc="original doc"),
        NestedField(2, "count", IntegerType()),
        NestedField(3, "temp_col", StringType()),
    )
    table = create_target_table(target_ice_catalog, unique_db_name, table_name, initial_schema)

    # Construct SchemaDiff
    # Note: field IDs in diff objects come from the "Desired" (Source) state.
    # In a real run, IDs might differ, but names match.
    diff = TableDiff(
        has_changes=True,
        schema_diff=SchemaDiff(
            columns_to_add=[NestedField(4, "email", StringType(), doc="new column")],
            columns_to_drop=["temp_col"],
            columns_to_alter=[{"column": "count", "desired": LongType()}, {"column": "id", "doc": "updated doc"}],
        ),
    )

    # when
    apply_diff_to_table(table, diff, allow_drops=True)

    # then
    updated_table = target_ice_catalog.load_table(f"{unique_db_name}.{table_name}")
    new_schema = updated_table.schema()

    # 1. Check Add
    assert new_schema.find_field("email").field_type == StringType()

    # 2. Check Drop
    with pytest.raises(ValueError):
        new_schema.find_field("temp_col")

    # 3. Check Alter Type (Int -> Long is safe)
    assert new_schema.find_field("count").field_type == LongType()

    # 4. Check Alter Doc
    assert new_schema.find_field("id").doc == "updated doc"


def test_apply_property_changes(target_ice_catalog, unique_db_name):
    """
    Scenario: Add new properties, update existing ones, and remove obsolete ones.
    """
    # given
    table_name = "prop_test"
    table = create_target_table(
        target_ice_catalog,
        unique_db_name,
        table_name,
        schema=Schema(NestedField(1, "id", IntegerType())),
        properties={"keep": "yes", "update_me": "old", "remove_me": "bye"},
    )

    diff = TableDiff(
        has_changes=True,
        properties_to_set={"update_me": "new", "new_prop": "hello"},
        properties_to_remove=["remove_me"],
    )

    # when
    apply_diff_to_table(table, diff, allow_drops=False)

    # then
    updated_table = target_ice_catalog.load_table(f"{unique_db_name}.{table_name}")
    props = updated_table.properties

    assert props["keep"] == "yes"
    assert props["update_me"] == "new"
    assert props["new_prop"] == "hello"
    assert "remove_me" not in props


def test_apply_partition_evolution(target_ice_catalog, unique_db_name):
    """
    Scenario: Change partitioning from Unpartitioned -> Partitioned by 'ts' (Day).
    """
    # given
    table_name = "part_test"

    initial_schema = Schema(NestedField(1, "id", IntegerType()), NestedField(2, "ts", TimestampType()))
    table = create_target_table(target_ice_catalog, unique_db_name, table_name, initial_schema)

    # Desired State (Source)
    desired_schema = Schema(NestedField(1001, "id", IntegerType()), NestedField(1002, "ts", TimestampType()))

    desired_spec = PartitionSpec(PartitionField(source_id=1002, field_id=1000, transform=DayTransform(), name="ts_day"))

    diff = TableDiff(
        has_changes=True,
        partition_spec_changed=True,
        desired_partition_spec=desired_spec,
        desired_schema=desired_schema,
    )

    # when
    apply_diff_to_table(table, diff, allow_drops=False)

    # then
    updated_table = target_ice_catalog.load_table(f"{unique_db_name}.{table_name}")
    spec = updated_table.spec()

    assert len(spec.fields) == 1
    field = spec.fields[0]

    assert field.name == "ts_day"
    assert str(field.transform) == "day"
    # Verify it bound to the correct column in the TARGET schema (ID=2, not 1002)
    assert field.source_id == 2


def test_apply_sort_order_logs_warning(target_ice_catalog, unique_db_name, caplog):
    """
    Scenario: Sort order changes are detected.
    Expected: Warning log is emitted (since we skipped implementation), no crash.
    """
    # given
    table_name = "sort_test"
    table = create_target_table(
        target_ice_catalog, unique_db_name, table_name, Schema(NestedField(1, "id", IntegerType()))
    )

    diff = TableDiff(
        has_changes=True,
        sort_order_changed=True,  # Trigger the logic
    )

    # when
    with caplog.at_level(logging.WARNING):
        apply_diff_to_table(table, diff, allow_drops=False)

    # then
    assert "SKIPPING Sort Order update" in caplog.text


def test_no_changes_returns_early(target_ice_catalog, unique_db_name, caplog):
    """
    Scenario: Diff has no changes.
    Expected: Info log, no transaction started.
    """
    # given
    table_name = "no_change_test"
    table = create_target_table(
        target_ice_catalog, unique_db_name, table_name, Schema(NestedField(1, "id", IntegerType()))
    )

    diff = TableDiff(has_changes=False)

    # when
    with caplog.at_level(logging.INFO):
        apply_diff_to_table(table, diff, allow_drops=False)

    # then
    assert "No changes detected" in caplog.text
    assert "Starting transaction" not in caplog.text


def _create_v1_table(catalog, db, table_name):
    return create_target_table(
        catalog, db, table_name, Schema(NestedField(1, "id", IntegerType())), properties={"format-version": "1"}
    )


def _upgrade_and_add_column_diff():
    return TableDiff(
        has_changes=True,
        schema_diff=SchemaDiff(columns_to_add=[NestedField(2, "email", StringType())]),
        current_format_version=1,
        desired_format_version=2,
    )


def test_apply_format_upgrade_with_ddl_change_is_one_commit(target_ice_catalog, unique_db_name):
    """
    Scenario: v1 table; the plan upgrades to v2 and adds a column, with --allow-format-upgrade.
    Result: Both changes land, as ONE new metadata version (single atomic commit).
    """
    # given
    table = _create_v1_table(target_ice_catalog, unique_db_name, "upgrade_me")
    versions_before = len(table.metadata.metadata_log)

    # when
    apply_diff_to_table(table, _upgrade_and_add_column_diff(), allow_drops=False, allow_format_upgrade=True)

    # then
    updated = target_ice_catalog.load_table(f"{unique_db_name}.upgrade_me")
    assert updated.metadata.format_version == 2
    assert updated.schema().find_field("email").field_type == StringType()
    assert len(updated.metadata.metadata_log) == versions_before + 1


def test_apply_format_upgrade_without_flag_changes_nothing(target_ice_catalog, unique_db_name):
    """
    Scenario: Same plan, without --allow-format-upgrade.
    Result: Fails before the transaction; neither the upgrade nor the column is applied.
    """
    # given
    table = _create_v1_table(target_ice_catalog, unique_db_name, "keep_v1")

    # then
    with pytest.raises(RuntimeError, match="--allow-format-upgrade"):
        apply_diff_to_table(table, _upgrade_and_add_column_diff(), allow_drops=False)

    unchanged = target_ice_catalog.load_table(f"{unique_db_name}.keep_v1")
    assert unchanged.metadata.format_version == 1
    assert [f.name for f in unchanged.schema().fields] == ["id"]


def test_apply_format_downgrade_always_fails(target_ice_catalog, unique_db_name):
    # given
    table = create_target_table(
        target_ice_catalog, unique_db_name, "v2_table", Schema(NestedField(1, "id", IntegerType()))
    )
    diff = TableDiff(has_changes=True, current_format_version=2, desired_format_version=1)

    # then: even with the upgrade flag
    with pytest.raises(RuntimeError, match="cannot be downgraded"):
        apply_diff_to_table(table, diff, allow_drops=False, allow_format_upgrade=True)
    assert target_ice_catalog.load_table(f"{unique_db_name}.v2_table").metadata.format_version == 2
