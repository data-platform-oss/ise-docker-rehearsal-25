from iceberg_schema_evolution.models import IcebergMetadata, IcebergSupportedObjectType
from iceberg_schema_evolution.plan.diff.db_diff import calculate_database_diff


def test_no_changes():
    """
    Scenario: Current and Desired states are identical.
    """
    # given
    props = {"owner": "data-team", "location": "s3://bucket/db"}
    current = IcebergMetadata(resource_type=IcebergSupportedObjectType.NAMESPACE, schema=None, properties=props)

    desired = IcebergMetadata(resource_type=IcebergSupportedObjectType.NAMESPACE, schema=None, properties=props)

    # when
    diff = calculate_database_diff(current, desired)

    # then
    assert diff.has_changes is False
    assert diff.properties_to_set == {}
    assert diff.properties_to_remove == []


def test_update_property_value():
    """
    Scenario: An existing property value is changed.
    """
    # given
    current = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE, schema=None, properties={"cost_center": "100"}
    )
    desired = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE, schema=None, properties={"cost_center": "200"}
    )

    # when
    diff = calculate_database_diff(current, desired)

    # then
    assert diff.has_changes is True
    assert diff.properties_to_set == {"cost_center": "200"}
    assert diff.properties_to_remove == []


def test_add_new_property():
    """
    Scenario: A new property is introduced in the desired state.
    """
    # given
    current = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE, schema=None, properties={"existing": "val"}
    )
    desired = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE,
        schema=None,
        properties={"existing": "val", "new_prop": "hello"},
    )

    # when
    diff = calculate_database_diff(current, desired)

    # then
    assert diff.has_changes is True
    assert diff.properties_to_set == {"new_prop": "hello"}
    assert diff.properties_to_remove == []


def test_remove_property():
    """
    Scenario: A property exists in current but is missing in desired.
    """
    # given
    current = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE,
        schema=None,
        properties={"keep_me": "yes", "delete_me": "now"},
    )
    desired = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE, schema=None, properties={"keep_me": "yes"}
    )

    # when
    diff = calculate_database_diff(current, desired)

    # then
    assert diff.has_changes is True
    assert diff.properties_to_remove == ["delete_me"]
    assert diff.properties_to_set == {}


def test_update_special_fields_location_and_comment():
    """
    Scenario: Location and Comment fields are updated.
    The function merges these into properties_to_set.
    """
    # given
    current = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE,
        schema=None,
        properties={"location": "s3://old", "comment": "Old Description"},
    )

    desired = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE,
        schema=None,
        properties={"location": "s3://new", "comment": "New Description"},
    )

    # when
    diff = calculate_database_diff(current, desired)

    # then
    assert diff.has_changes is True
    assert diff.properties_to_set["location"] == "s3://new"
    assert diff.properties_to_set["comment"] == "New Description"


def test_ignore_app_managed_properties_on_removal():
    """
    Scenario: System properties starting with 'app-managed-' should NOT be removed
    even if they are missing from the desired state.
    """
    # given
    current = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE,
        schema=None,
        properties={"user_prop": "foo", "app-managed-last-updated": "2024-01-01", "app-managed-version": "v1"},
    )

    # Desired state (user file) naturally assumes these don't exist or doesn't define them
    desired = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE, schema=None, properties={"user_prop": "foo"}
    )

    # when
    diff = calculate_database_diff(current, desired)

    # then
    assert diff.has_changes is False
    assert diff.properties_to_remove == []  # Should NOT contain app-managed keys


def test_mixed_complex_changes():
    """
    Scenario: Combination of insert, update, removal, and no-op.
    """
    # given
    current = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE,
        schema=None,
        properties={"stay": "same", "update_me": "old_val", "remove_me": "bye", "app-managed-id": "protected"},
    )

    desired = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE,
        schema=None,
        properties={"stay": "same", "update_me": "new_val", "add_me": "hi", "comment": "New Comment"},
    )

    # when
    diff = calculate_database_diff(current, desired)

    # then
    assert diff.has_changes is True

    # Check Sets (Updates + Adds + Special Fields)
    assert diff.properties_to_set == {"update_me": "new_val", "add_me": "hi", "comment": "New Comment"}

    # Check Removals (Excluding app-managed)
    assert diff.properties_to_remove == ["remove_me"]


def test_catalog_managed_namespace_properties_are_ignored():
    """
    Scenario: The target namespace still has 'owner' (the Spark user of an older run) and the catalog's 'exists'
    marker; the desired side has a different owner.
    Result: Neither is set nor removed.
    """
    # given
    current = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE,
        schema=None,
        properties={"owner": "ci-runner", "exists": "true", "team": "sales"},
    )
    desired = IcebergMetadata(
        resource_type=IcebergSupportedObjectType.NAMESPACE, schema=None, properties={"owner": "mnork", "team": "sales"}
    )

    # when
    diff = calculate_database_diff(current, desired)

    # then
    assert diff.has_changes is False
    assert diff.properties_to_set == {}
    assert diff.properties_to_remove == []
