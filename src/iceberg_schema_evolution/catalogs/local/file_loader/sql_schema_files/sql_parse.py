import sqlglot
from sqlglot import exp
from sqlglot.dialects.spark import Spark
from sqlglot.errors import ParseError
from sqlglot.tokens import Token, TokenType

from iceberg_schema_evolution.models import (
    CATALOG_MANAGED_NAMESPACE_PROPERTIES,
    CATALOG_MANAGED_TABLE_PROPERTIES,
    IcebergIdentifier,
    IcebergSupportedObjectType,
)


def extract_iceberg_object_identifier(ddl_sql: str) -> IcebergIdentifier:
    """
    Parses SQL and returns IcebergIdentifier(catalog_name, schema_name, table_name).
    """
    sql_without_db_properties, db_properties = _split_namespace_properties(ddl_sql)
    parsed = sqlglot.parse_one(sql_without_db_properties, read="spark")

    if not isinstance(parsed, exp.Create):
        raise ValueError(f"Not a CREATE statement, but {type(parsed)}: {ddl_sql}")

    # Unwraps the Schema to get the Table if columns are present, otherwise keeps parsed.this
    target_node = parsed.this.this if isinstance(parsed.this, exp.Schema) else parsed.this

    name_parts = [p.name for p in target_node.parts]

    match parsed.kind:
        case "DATABASE" | "SCHEMA":
            schema_name = name_parts[-1]
            catalog_name = name_parts[-2] if len(name_parts) > 1 else None
            identifier = IcebergIdentifier(catalog_name, schema_name, None, IcebergSupportedObjectType.NAMESPACE)
            _reject_catalog_managed_namespace_properties(db_properties, identifier)
            return identifier
        case "TABLE":
            table_name = name_parts[-1]
            schema_name = name_parts[-2] if len(name_parts) > 1 else None
            catalog_name = name_parts[-3] if len(name_parts) > 2 else None
            identifier = IcebergIdentifier(catalog_name, schema_name, table_name, IcebergSupportedObjectType.TABLE)
            _reject_catalog_managed_table_clauses(parsed, identifier)
            return identifier
        # Fallback for things that aren't supported (Index, Role, Sequence etc)
        case _:
            raise ValueError(f"Unsupported object type: {parsed.kind} in DDL:\n {ddl_sql}")


# Spark's CREATE DATABASE accepts both spellings of the property clause.
_NAMESPACE_PROPERTY_CLAUSES = frozenset({"DBPROPERTIES", "PROPERTIES"})
_NAMESPACE_KINDS = frozenset({TokenType.DATABASE, TokenType.SCHEMA})


def _split_namespace_properties(ddl_sql: str) -> tuple[str, dict[str, str]]:
    """
    sqlglot (read="spark") cannot parse `WITH DBPROPERTIES (...)` / `WITH PROPERTIES (...)` on CREATE DATABASE and
    falls back to an opaque exp.Command. Cut the clause out of the statement (by token offsets, so quotes, parentheses
    and comments inside it are handled by the tokenizer) and parse its key/value list on its own.

    Returns the statement without the clause and the declared properties ({} when there is no clause). Statements
    other than CREATE DATABASE/SCHEMA are returned unchanged.
    """
    tokens = Spark().tokenize(ddl_sql)
    if len(tokens) < 2 or tokens[0].token_type != TokenType.CREATE or tokens[1].token_type not in _NAMESPACE_KINDS:
        return ddl_sql, {}

    for i in range(len(tokens) - 2):
        with_, clause, l_paren = tokens[i], tokens[i + 1], tokens[i + 2]
        if (
            with_.token_type == TokenType.WITH
            and clause.text.upper() in _NAMESPACE_PROPERTY_CLAUSES
            and l_paren.token_type == TokenType.L_PAREN
        ):
            r_paren = _matching_r_paren(tokens, i + 2)
            if r_paren is None:
                raise ValueError(f"Unbalanced parentheses in WITH {clause.text} clause:\n {ddl_sql}")
            properties_sql = ddl_sql[l_paren.start : r_paren.end + 1]
            remaining_sql = ddl_sql[: with_.start] + " " + ddl_sql[r_paren.end + 1 :]
            return remaining_sql, _parse_property_list(properties_sql, clause.text, ddl_sql)

    return ddl_sql, {}


def _matching_r_paren(tokens: list[Token], l_paren_index: int) -> Token | None:
    depth = 0
    for token in tokens[l_paren_index:]:
        if token.token_type == TokenType.L_PAREN:
            depth += 1
        elif token.token_type == TokenType.R_PAREN:
            depth -= 1
            if depth == 0:
                return token
    return None


def _parse_property_list(properties_sql: str, clause: str, ddl_sql: str) -> dict[str, str]:
    # Same key/value grammar as TBLPROPERTIES, so databases and tables accept the same property syntax.
    try:
        parsed = sqlglot.parse_one(f"CREATE TABLE _ TBLPROPERTIES {properties_sql}", read="spark")
    except ParseError as e:
        raise ValueError(f"Invalid WITH {clause} clause, expected ('key'='value', ...):\n {ddl_sql}") from e
    return _key_value_properties(parsed)


def _reject_catalog_managed_namespace_properties(properties: dict[str, str], identifier: IcebergIdentifier) -> None:
    """Spark sets the namespace owner itself and the catalog owns the 'exists' marker; neither can be declared."""
    reserved = sorted(k for k in properties if k.lower() in CATALOG_MANAGED_NAMESPACE_PROPERTIES)
    if reserved:
        raise ValueError(
            f"Database {identifier.fully_qualified_name}: DBPROPERTIES {reserved} are reserved and managed by the "
            f"catalog; remove them."
        )


def _reject_catalog_managed_table_clauses(parsed: exp.Create, identifier: IcebergIdentifier) -> None:
    """
    A table's location and owner are decided by the target catalog, not by the schema files: the tool never sends
    them to the target, so accepting them here would silently ignore what the developer wrote.
    """
    name = identifier.fully_qualified_name
    if parsed.find(exp.LocationProperty):
        raise ValueError(
            f"Table {name}: LOCATION is not supported on CREATE TABLE. Tables are created under their database's "
            f"location in the target catalog; set LOCATION on the CREATE DATABASE statement instead."
        )
    reserved = sorted(k for k in _key_value_properties(parsed) if k.lower() in CATALOG_MANAGED_TABLE_PROPERTIES)
    if reserved:
        raise ValueError(
            f"Table {name}: TBLPROPERTIES {reserved} are reserved and managed by the catalog; remove them. "
            f"To place tables in a specific location, set LOCATION on the CREATE DATABASE statement."
        )


def extract_declared_properties(ddl_sql: str) -> dict[str, str]:
    """Returns the TBLPROPERTIES of a CREATE TABLE exactly as written in the DDL."""
    return _key_value_properties(sqlglot.parse_one(ddl_sql, read="spark"))


def _key_value_properties(parsed: exp.Expression) -> dict[str, str]:
    # Only plain 'key'='value' entries: clauses such as LOCATION or USING are Property subclasses.
    return {
        _property_text(p.this): _property_text(p.args["value"])
        for p in parsed.find_all(exp.Property)
        if type(p) is exp.Property
    }


def _property_text(node: exp.Expression) -> str:
    # Spark stores keys and values as plain strings: an unquoted key such as write.format.default is a Dot of
    # identifiers, and a boolean value is stored as 'true'/'false'.
    if isinstance(node, exp.Dot):
        return ".".join(part.name for part in node.flatten())
    if isinstance(node, exp.Boolean):
        return "true" if node.this else "false"
    return node.name
