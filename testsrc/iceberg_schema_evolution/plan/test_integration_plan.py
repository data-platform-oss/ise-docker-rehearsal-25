from pyiceberg.schema import Schema
from pyiceberg.types import IntegerType, NestedField, StringType

from iceberg_schema_evolution.catalogs.local.file_loader.file_loader_models import (
    LoadedDatabase,
    LoadedDDLs,
    LoadedTable,
)
from iceberg_schema_evolution.models import IcebergIdentifier, IcebergSupportedObjectType
from iceberg_schema_evolution.plan.models import PlanAction
from iceberg_schema_evolution.plan.plan import build_evolution_plans


def build_loaded_ddls_from_catalog(catalog, db_name: str) -> LoadedDDLs:
    """
    Scans the 'Local' (Source) catalog and builds the LoadedDDLs object
    that the planner expects as input.
    """
    db_ident = IcebergIdentifier(None, db_name, None, IcebergSupportedObjectType.NAMESPACE)

    tables = []
    try:
        table_list = catalog.list_tables(db_name)
        for t_tuple in table_list:
            t_name = t_tuple[1]
            t_ident = IcebergIdentifier(None, db_name, t_name, IcebergSupportedObjectType.TABLE)
            tables.append(LoadedTable(identifier=t_ident, file_info=None))
    except Exception:
        pass

    loaded_db = LoadedDatabase(identifier=db_ident, file_info=None, tables=tables)
    return LoadedDDLs(databases={db_name: loaded_db})


def filter_plans_for_db(plans, db_name):
    """
    Since the Target Catalog is shared across tests (Session Scope),
    the planner will generate DROP plans for databases created by other tests.
    We filter those out to verify only the logic for the current test case.
    """
    return [p for p in plans if p.identifier.db == db_name]


def test_plan_create_full_stack(source_ice_catalog, target_ice_catalog, unique_db_name):
    """
    Scenario: Source has DB+Table. Target is empty.
    Result: Plans to CREATE both.
    """
    # given
    source_ice_catalog.create_namespace(unique_db_name)
    source_ice_catalog.create_table(f"{unique_db_name}.users", schema=Schema(NestedField(1, "id", IntegerType())))

    loaded_ddls = build_loaded_ddls_from_catalog(source_ice_catalog, unique_db_name)

    # when
    all_plans = build_evolution_plans(loaded_ddls, source_ice_catalog, target_ice_catalog)

    # Filter noise from other tests
    plans = filter_plans_for_db(all_plans, unique_db_name)

    # then
    assert len(plans) == 2

    # 1. DB Create
    db_plan = plans[0]
    assert db_plan.identifier.db == unique_db_name
    assert db_plan.action == PlanAction.CREATE

    # 2. Table Create
    tbl_plan = plans[1]
    assert tbl_plan.identifier.table == "users"
    assert tbl_plan.action == PlanAction.CREATE


def test_plan_update_detection(source_ice_catalog, target_ice_catalog, unique_db_name):
    """
    Scenario: Source and Target both have 'users'.
              Source adds a column 'email'.
    Result: Plan UPDATE for table.
    """
    # given
    schema_v1 = Schema(NestedField(1, "id", IntegerType()))

    source_ice_catalog.create_namespace(unique_db_name)
    target_ice_catalog.create_namespace(unique_db_name)

    source_ice_catalog.create_table(f"{unique_db_name}.users", schema=schema_v1)
    target_ice_catalog.create_table(f"{unique_db_name}.users", schema=schema_v1)

    # NOW: Source evolves
    with source_ice_catalog.load_table(f"{unique_db_name}.users").transaction() as txn:
        with txn.update_schema() as schema_txn:
            schema_txn.add_column("email", StringType())

    loaded_ddls = build_loaded_ddls_from_catalog(source_ice_catalog, unique_db_name)

    # when
    all_plans = build_evolution_plans(loaded_ddls, source_ice_catalog, target_ice_catalog)
    plans = filter_plans_for_db(all_plans, unique_db_name)

    # then
    assert len(plans) == 2

    # DB Plan (No change)
    assert plans[0].action == PlanAction.NO_OP

    # Table Plan (Update)
    tbl_plan = plans[1]
    assert tbl_plan.identifier.table == "users"
    assert tbl_plan.action == PlanAction.UPDATE
    assert tbl_plan.has_changes is True
    assert len(tbl_plan.table_diff.schema_diff.columns_to_add) == 1


def test_plan_drop_orphan_table(source_ice_catalog, target_ice_catalog, unique_db_name):
    """
    Scenario: Source has 'users'.
              Target has 'users' AND 'deprecated_logs'.
    Result: Plan DROP for 'deprecated_logs'.
    """
    # given
    # Source: Just 'users'
    source_ice_catalog.create_namespace(unique_db_name)
    source_ice_catalog.create_table(f"{unique_db_name}.users", schema=Schema(NestedField(1, "id", IntegerType())))

    # Target: 'users' AND 'deprecated_logs'
    target_ice_catalog.create_namespace(unique_db_name)
    target_ice_catalog.create_table(f"{unique_db_name}.users", schema=Schema(NestedField(1, "id", IntegerType())))
    target_ice_catalog.create_table(
        f"{unique_db_name}.deprecated_logs", schema=Schema(NestedField(1, "log_id", StringType()))
    )

    loaded_ddls = build_loaded_ddls_from_catalog(source_ice_catalog, unique_db_name)

    # when
    all_plans = build_evolution_plans(loaded_ddls, source_ice_catalog, target_ice_catalog)
    plans = filter_plans_for_db(all_plans, unique_db_name)

    # then
    # 1 DB Plan + 2 Table Plans = 3
    assert len(plans) == 3

    # Find the drop plan
    drop_plan = next(p for p in plans if p.identifier.table == "deprecated_logs")

    assert drop_plan.action == PlanAction.DROP
    assert drop_plan.desired_metadata is None
