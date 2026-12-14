from iceberg_schema_evolution.plan.apply.db_apply import apply_diff_to_database
from iceberg_schema_evolution.plan.diff.db_diff import DatabaseDiff


def test_apply_updates_persists_to_catalog(target_ice_catalog, unique_db_name):
    """
    Scenario: Apply a diff that sets new properties and updates existing ones.
    Verify: The catalog actually stores these values.
    """
    # given
    target_ice_catalog.create_namespace(unique_db_name, properties={"owner": "old_owner", "cost_center": "100"})

    diff = DatabaseDiff(
        has_changes=True,
        properties_to_set={
            "owner": "new_owner",  # Update existing
            "team": "data-platform",  # Add new
            "location": "s3://new/path",  # Update "special" field (virtualized as prop)
        },
        properties_to_remove=[],
    )

    # when
    apply_diff_to_database(target_ice_catalog, unique_db_name, diff)

    # then
    updated_props = target_ice_catalog.load_namespace_properties(unique_db_name)

    assert updated_props["owner"] == "new_owner"
    assert updated_props["team"] == "data-platform"
    assert updated_props["location"] == "s3://new/path"
    assert updated_props["cost_center"] == "100"  # Should remain untouched


def test_apply_removals_persists_to_catalog(target_ice_catalog, unique_db_name):
    """
    Scenario: Apply a diff that removes specific properties.
    Verify: The properties are gone from the catalog.
    """
    # given
    target_ice_catalog.create_namespace(unique_db_name, properties={"keep_me": "yes", "delete_me": "bye"})

    diff = DatabaseDiff(has_changes=True, properties_to_set={}, properties_to_remove=["delete_me"])

    # when
    apply_diff_to_database(target_ice_catalog, unique_db_name, diff)

    # then
    updated_props = target_ice_catalog.load_namespace_properties(unique_db_name)

    assert "keep_me" in updated_props
    assert "delete_me" not in updated_props


def test_apply_mixed_atomic_changes(target_ice_catalog, unique_db_name):
    """
    Scenario: A complex diff with mixed updates and removals.
    Verify: All changes are applied.
    (Note: PyIceberg's SQL catalog usually handles this in one transaction).
    """
    # given
    target_ice_catalog.create_namespace(unique_db_name, properties={"p1": "v1", "p2": "v2", "location": "s3://old"})

    diff = DatabaseDiff(
        has_changes=True,
        properties_to_set={
            "p1": "v1_updated",  # Update
            "p3": "v3_new",  # Add
            "location": "s3://new",  # Update special
        },
        properties_to_remove=["p2"],  # Remove
    )

    # when
    apply_diff_to_database(target_ice_catalog, unique_db_name, diff)

    # then
    updated_props = target_ice_catalog.load_namespace_properties(unique_db_name)

    assert updated_props["p1"] == "v1_updated"
    assert updated_props["p3"] == "v3_new"
    assert updated_props["location"] == "s3://new"
    assert "p2" not in updated_props


def test_apply_no_changes_does_nothing(target_ice_catalog, unique_db_name):
    """
    Scenario: Diff has has_changes=False.
    Verify: No error occurs, and state remains unchanged.
    """
    # given
    initial_props = {"static": "value"}
    target_ice_catalog.create_namespace(unique_db_name, properties=initial_props)

    diff = DatabaseDiff(has_changes=False)

    # when
    apply_diff_to_database(target_ice_catalog, unique_db_name, diff)

    # then
    current_props = target_ice_catalog.load_namespace_properties(unique_db_name)
    assert current_props == initial_props
