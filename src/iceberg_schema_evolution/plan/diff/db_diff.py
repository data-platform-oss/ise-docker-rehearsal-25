from dataclasses import dataclass, field

from iceberg_schema_evolution.models import CATALOG_MANAGED_NAMESPACE_PROPERTIES, IcebergMetadata


@dataclass
class DatabaseDiff:
    has_changes: bool = False
    properties_to_set: dict[str, str] = field(default_factory=dict)
    properties_to_remove: list[str] = field(default_factory=list)


def calculate_database_diff(current_db_state: IcebergMetadata, desired_db_state: IcebergMetadata) -> DatabaseDiff:
    diff = DatabaseDiff()

    # 1. Compare Updates & Inserts (Handles 'location', 'comment', and custom props)
    for key, desired_val in desired_db_state.properties.items():
        if key in CATALOG_MANAGED_NAMESPACE_PROPERTIES:
            continue
        current_val = current_db_state.properties.get(key)

        # Determine if changed
        if current_val != desired_val:
            diff.properties_to_set[key] = desired_val
            diff.has_changes = True

    # 2. Compare Removals
    for key in current_db_state.properties:
        # Ignore system properties
        if key.startswith(("app-managed-", "transient_")) or key in CATALOG_MANAGED_NAMESPACE_PROPERTIES:
            continue

        # If it exists in Current but NOT in Desired
        if key not in desired_db_state.properties:
            diff.properties_to_remove.append(key)
            diff.has_changes = True

    return diff
