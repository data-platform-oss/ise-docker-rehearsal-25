import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MavenJar:
    """A pinned Maven artifact. Both jars below are leaves (no transitive deps), so no resolver is needed."""

    group: str
    artifact: str
    version: str
    sha256: str

    @property
    def coordinate(self) -> str:
        return f"{self.group}:{self.artifact}:{self.version}"

    @property
    def file_name(self) -> str:
        return f"{self.artifact}-{self.version}.jar"

    def repo_path(self) -> str:
        """Standard Maven repository layout, served by Maven Central and every mirror vendor."""
        return f"{self.group.replace('.', '/')}/{self.artifact}/{self.version}/{self.file_name}"


ICEBERG_VERSION = "1.5.2"
SPARK_VERSION = "3.5"
SCALA_VERSION = "2.12"

# Single source of truth for the Spark jars: used by Ivy resolution (spark.jars.packages),
# by the offline fetch helper (`python -m iceberg_schema_evolution.jars`) and
# by SCHEMA_EVOLUTION_JARS_DIR (pre-downloaded jars). Bump version and sha256 together.
SPARK_JARS: tuple[MavenJar, ...] = (
    MavenJar(
        group="org.apache.iceberg",
        artifact=f"iceberg-spark-runtime-{SPARK_VERSION}_{SCALA_VERSION}",
        version=ICEBERG_VERSION,
        sha256="2aec4b78d806cc81d4e50325b351f6349c90de641544e644c6032f000938618b",
    ),
    MavenJar(
        group="org.xerial",
        artifact="sqlite-jdbc",
        version="3.42.0.0",
        sha256="53174d76087bb73cc29db9c02766fb921fd7fc652f7952f3609e0018e3dd5ded",
    ),
)


@dataclass(frozen=True)
class LocalPySparkConfig:
    JARS: tuple[MavenJar, ...] = SPARK_JARS
    REQUIRED_PKGS: str = ",".join(j.coordinate for j in SPARK_JARS)
    # When set, Spark loads the jars from this directory instead of resolving them through Ivy.
    JARS_DIR_ENV: str = "SCHEMA_EVOLUTION_JARS_DIR"


@dataclass(frozen=True)
class LocalIcebergCatalogConfig:
    def get_warehouse_path(self, run_id: str) -> str:
        p = f"/tmp/iceberg_warehouse/{run_id}"
        Path(p).mkdir(parents=True, exist_ok=True)
        logger.debug(f"Local Iceberg warehouse: {p}")
        return p

    def get_sqllite_db_path(self, run_id: str) -> str:
        p = f"/tmp/iceberg_db/{run_id}/iceberg_local.db"
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        logger.debug(f"Local Iceberg catalog DB: {p}")
        return p

    def get_pyiceberg_uri(self, run_id: str) -> str:
        return f"sqlite:///{self.get_sqllite_db_path(run_id)}?journal_mode=WAL&busy_timeout=30000"

    def get_spark_uri(self, run_id: str) -> str:
        return f"jdbc:sqlite:{self.get_sqllite_db_path(run_id)}?journal_mode=WAL&busy_timeout=30000"


@dataclass(frozen=True)
class GlobalConfig:
    spark: LocalPySparkConfig = LocalPySparkConfig()
    local_ice_catalog: LocalIcebergCatalogConfig = LocalIcebergCatalogConfig()


CONFIG = GlobalConfig()
