from dataclasses import dataclass, field
from typing import Any

from pyiceberg.partitioning import PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.table.sorting import SortOrder
from pyiceberg.types import NestedField

from iceberg_schema_evolution.models import (
    CATALOG_MANAGED_TABLE_PROPERTIES,
    ENGINE_DEFAULT_TABLE_PROPERTIES,
    IcebergMetadata,
)


@dataclass
class SchemaDiff:
    # Explicit actions are clearer than state descriptions
    columns_to_add: list[NestedField] = field(default_factory=list)
    columns_to_drop: list[str] = field(default_factory=list)

    # Structure: {'column': 'name', 'desired': IcebergType, 'doc': 'comment', 'required': bool}
    columns_to_alter: list[dict[str, Any]] = field(default_factory=list)

    def has_changes(self) -> bool:
        return bool(self.columns_to_add or self.columns_to_drop or self.columns_to_alter)


@dataclass
class TableDiff:
    has_changes: bool = False

    # 1. Schema Changes
    schema_diff: SchemaDiff = field(default_factory=SchemaDiff)

    # 2. Property Changes
    properties_to_set: dict[str, str] = field(default_factory=dict)
    properties_to_remove: list[str] = field(default_factory=list)

    # 3. Partitioning
    partition_spec_changed: bool = False
    desired_partition_spec: PartitionSpec | None = None

    # 4. Sorting
    sort_order_changed: bool = False
    desired_sort_order: SortOrder | None = None

    # Helper: Holds the full desired schema object (useful for partition ID resolution)
    desired_schema: Schema | None = None

    # 5. Format version (a metadata field, not a property). Both set only when they differ.
    current_format_version: int | None = None
    desired_format_version: int | None = None

    @property
    def format_version_changed(self) -> bool:
        return self.desired_format_version is not None

    @property
    def is_format_downgrade(self) -> bool:
        return self.format_version_changed and self.desired_format_version < self.current_format_version


def calculate_table_diff(current: IcebergMetadata, desired: IcebergMetadata) -> TableDiff:
    """
    Orchestrator function that delegates comparison logic to specialized helpers.
    Cognitive Complexity is now minimized.
    """
    diff = TableDiff()
    diff.desired_schema = desired.schema

    # 1. Schema
    diff.schema_diff = _calculate_schema_diff(current.schema, desired.schema)
    if diff.schema_diff.has_changes():
        diff.has_changes = True

    # 2. Properties
    to_set, to_remove = _calculate_property_diff(current.properties, desired.properties)
    if to_set or to_remove:
        diff.properties_to_set = to_set
        diff.properties_to_remove = to_remove
        diff.has_changes = True

    # 3. Partitioning
    if _check_partition_changes(diff, current, desired):
        diff.has_changes = True

    # 4. Sorting
    if _check_sort_order_changes(diff, current, desired):
        diff.has_changes = True

    # 5. Format version: compared only when the desired side declares one
    if _check_format_version_changes(diff, current, desired):
        diff.has_changes = True

    return diff


def _calculate_schema_diff(current_schema: Schema, desired_schema: Schema) -> SchemaDiff:
    """Identifies columns to add, drop, or alter."""
    diff = SchemaDiff()
    current_cols = {f.name: f for f in current_schema.fields}
    desired_cols = {f.name: f for f in desired_schema.fields}

    # A. ADD and ALTER
    for name, desired_col in desired_cols.items():
        if name not in current_cols:
            diff.columns_to_add.append(desired_col)
        else:
            changes = _detect_column_changes(current_cols[name], desired_col)
            if changes:
                diff.columns_to_alter.append(changes)

    # B. DROP
    for name in current_cols:
        if name not in desired_cols:
            diff.columns_to_drop.append(name)

    return diff


def _detect_column_changes(current_col: NestedField, desired_col: NestedField) -> dict[str, Any]:
    """Helper to compare individual column attributes."""
    changes = {}

    if current_col.field_type != desired_col.field_type:
        changes["desired"] = desired_col.field_type

    if current_col.required != desired_col.required:
        changes["required"] = desired_col.required

    # Normalize comments to avoid None vs "" false positives
    if (current_col.doc or "") != (desired_col.doc or ""):
        changes["doc"] = desired_col.doc

    if changes:
        changes["column"] = current_col.name

    return changes


def _calculate_property_diff(
    current_props: dict[str, str], desired_props: dict[str, str]
) -> tuple[dict[str, str], list[str]]:
    """
    Identifies properties to set (add/update) and remove. Catalog-managed properties are ignored on both sides;
    engine-default properties are set when desired but never removed.
    """
    to_set = {}
    to_remove = []

    for key, value in desired_props.items():
        if key in CATALOG_MANAGED_TABLE_PROPERTIES:
            continue
        if key not in current_props or current_props[key] != value:
            to_set[key] = value

    for key in current_props:
        # Engine defaults present only on the target are "not declared": leave them as they are.
        if key in CATALOG_MANAGED_TABLE_PROPERTIES or key in ENGINE_DEFAULT_TABLE_PROPERTIES:
            continue
        if key not in desired_props and not key.startswith("app-managed-"):
            to_remove.append(key)

    return to_set, to_remove


def _check_partition_changes(diff: TableDiff, current: IcebergMetadata, desired: IcebergMetadata) -> bool:
    """Updates the diff object if partition specs differ."""
    if current.partition_spec != desired.partition_spec:
        diff.partition_spec_changed = True
        diff.desired_partition_spec = desired.partition_spec
        return True
    return False


def _check_sort_order_changes(diff: TableDiff, current: IcebergMetadata, desired: IcebergMetadata) -> bool:
    """Updates the diff object if sort orders differ."""
    if current.sort_order != desired.sort_order:
        diff.sort_order_changed = True
        diff.desired_sort_order = desired.sort_order
        return True
    return False


def _check_format_version_changes(diff: TableDiff, current: IcebergMetadata, desired: IcebergMetadata) -> bool:
    """Updates the diff object if a declared format version differs from the current one."""
    if desired.format_version is None or current.format_version is None:
        return False
    if desired.format_version == current.format_version:
        return False
    diff.current_format_version = current.format_version
    diff.desired_format_version = desired.format_version
    return True
