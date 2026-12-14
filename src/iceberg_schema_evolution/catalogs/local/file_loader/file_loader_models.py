from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from iceberg_schema_evolution.models import IcebergIdentifier


@dataclass(frozen=True)
class FileInfo:
    file_path: Path
    file_content: str | dict


@dataclass(frozen=True)
class LoadedTable:
    identifier: IcebergIdentifier
    file_info: FileInfo
    # Table properties exactly as written in the schema file (TBLPROPERTIES / YAML 'properties'). Lets the planner
    # tell what the developer declared apart from what the engine added when it materialized the table.
    declared_properties: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class LoadedDatabase:
    identifier: IcebergIdentifier
    file_info: FileInfo
    tables: list[LoadedTable]


@dataclass(frozen=True)
class LoadedDDLs:
    databases: dict[str, LoadedDatabase]


class DDLsFileFormat(Enum):
    SQL = 1
    YAML = 2

    @property
    def file_extensions(self) -> set[str]:
        """Returns the set of valid file suffixes for this format."""
        if self == DDLsFileFormat.YAML:
            return {".yaml", ".yml"}
        elif self == DDLsFileFormat.SQL:
            return {".sql"}
        return set()
