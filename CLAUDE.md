# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A declarative schema-evolution CLI for Apache Iceberg (Terraform-style): local SQL or YAML definitions are the desired state, and the tool diffs them against a target catalog (currently JDBC only: Postgres/SQLite + S3/MinIO) and either prints the plan (`dry-run`) or applies it (`apply`). Entry point: `iceberg-schema-evolution` → `iceberg_schema_evolution.main:main`.

## Environment

- Python 3.11 (`.python-version`), managed with `uv`.
- Java 17 is required at runtime and in tests (PySpark). `.sdkmanrc` pins `java=17.0.21.0+9-tem`.
- Spark jars (`iceberg-spark-runtime`, `sqlite-jdbc`) are pinned by version **and sha256** in `catalogs/local/config.py` (`SPARK_JARS`). Bump both fields together; get the hash from `shasum -a 256` of the jar downloaded from Maven Central. Both jars are leaves (no transitive deps), so no Maven/Gradle is needed. `local_catalog._get_spark_jars_config` chooses where Spark gets them:
  - `SCHEMA_EVOLUTION_JARS_DIR` set: `spark.jars` from that dir (no Ivy, no network). Missing jars raise `JarError`. This is the Docker image's mode.
  - otherwise: `spark.jars.packages` resolved through Ivy on first session (needs network or a warm Ivy cache; mirrors via `--spark-conf spark.jars.repositories=...`).
  - `python -m iceberg_schema_evolution.jars fetch --dest DIR [--repo URL]` downloads and verifies them (`MAVEN_REPO_URL` env as fallback repo).
- Proxy env vars (`http_proxy`/`https_proxy`/`no_proxy`) are translated into JVM options in `local_catalog._get_spark_proxy_config`.
- `--spark-conf KEY=VALUE` (repeatable; `SPARK_CONF` newline-separated in the Docker entrypoint) is merged into the local Spark session config.
- Docker is required only for E2E tests (testcontainers: Postgres + `adobe/s3mock` as the S3-compatible store; MinIO images are no longer freely pullable).

## Commands

```bash
uv sync --all-groups                 # dev + test deps
uv run ruff check .                  # lint (CI runs this; rules E,F,I,UP; line length 120)
uv run ruff format .                 # format (pre-commit runs ruff --fix + ruff format)
uv run task test                     # unit + integration, excludes e2e; runs with -n2 (xdist)
uv run task e2e                      # e2e only, serial (-n0), needs Docker
uv run pytest testsrc/iceberg_schema_evolution/plan/diff/test_table_diff.py::test_name -n0 --no-cov
```

Pytest notes (all from `pyproject.toml` `addopts`):
- Coverage is always on, and `fail_under = 90.50` applies to `task test`. When running a single test, pass `--no-cov` or the run fails on coverage. `task e2e` lowers the threshold to 60.
- `filterwarnings = error`: a new warning category that isn't ignored fails tests.
- `--import-mode=importlib`. Tests import via the full package path `iceberg_schema_evolution....`.
- `conftest.py` forces every `@pytest.mark.e2e` test into one xdist group so they run serially.

## Pipeline architecture

`main.run_schema_evolution_pipeline` runs these stages in order:

1. **Load files** (`catalogs/local/file_loader/`): `sql_schema_files` or `yaml_schema_files`, chosen by `--ddl-format`. Each loader walks `--schemas-dir` recursively in two passes: databases first, then tables. A table whose database has no definition file raises an error. The directory layout doesn't matter; object identity comes from file content (the SQL is parsed with sqlglot; YAML uses `kind`/`database_name`/`table_name`). YAML is checked against the JSON Schemas in `yaml_schema_definitions/`. Result: `LoadedDDLs` → `LoadedDatabase` → `LoadedTable`.
2. **Materialize the desired state locally** (`schemas_local_materializer.py`, `local_catalog.py`): starts a local PySpark session with an Iceberg JdbcCatalog backed by SQLite under `/tmp/iceberg_db/<run_id>` and `/tmp/iceberg_warehouse/<run_id>`, then executes every DDL there. YAML is first turned into Spark SQL by `yaml_to_sql_convertor` (Jinja templates). Spark acts as the validator: if Spark can't create the object, the run fails before the target is touched.
3. **Read both sides through PyIceberg**: `load_local_catalog` opens the same SQLite catalog as a PyIceberg `sql` catalog; `target_catalog.py` builds the target catalog from the CLI args. `common_catalog_functions.extract_full_metadata` normalizes either side into an `IcebergMetadata`.
4. **Plan** (`plan/plan.py`, `plan/diff/`): `build_evolution_plans` returns a list of `EvolutionPlan` (`CREATE`/`UPDATE`/`DROP`/`NO_OP`). Databases and tables that exist in the target but not locally become `DROP` plans. `table_diff` covers schema (add/drop/rename/type/nullability), properties, partition spec and sort order; `db_diff` covers namespace properties.
5. **Report / apply**: `plan/dry_run/diff_print.py` renders the diffs with Rich. In `apply` mode, `main._execute_plans` dispatches each plan: creates go through catalog calls, updates through `plan/apply/table_apply.py` / `db_apply.py`, which use PyIceberg transactions (no SQL is sent to the target).

Spark is used only for local validation and building the desired state. Every read or write against the target goes through PyIceberg.

## Safety semantics (keep these when changing apply logic)

- A table or database dropped from the local files is an orphan. Without `--allow-drops` it is skipped with a warning and the run exits 0. Namespace drops first drop the tables inside, recursively.
- A column removed from a table's definition is a schema violation. Without `--allow-drops` the apply fails (exit 1).
- Sort-order evolution is not supported: sort order is set only when a table is created.
- `information_schema` is never planned for a drop.
- Format-version upgrades (declared `'format-version'` higher than the target's) fail without `--allow-format-upgrade`; downgrades always fail. The upgrade is the first update in the table's single PyIceberg transaction.
- "Diff only what is declared": the format version and engine defaults (`ENGINE_DEFAULT_TABLE_PROPERTIES`) are compared only when the schema file sets them (`LoadedTable.declared_properties`, applied in `plan._as_declared`); CREATE still copies everything the local run produced. Catalog/run-owned keys (`CATALOG_MANAGED_TABLE_PROPERTIES`, `CATALOG_MANAGED_NAMESPACE_PROPERTIES` in `models.py`) are never diffed or written, and are rejected in the schema files.

## Tests

`testsrc/` mirrors `src/`. Integration tests (such as `plan/test_integration_plan.py`) use real SQLite-backed source and target catalogs plus a Spark session, built from the helpers in `conftest.py`. `test_e2e_cli.py` runs the full CLI against Postgres + MinIO containers. Sample schemas live in `src/resources/schemas_sql/` and `src/resources/schemas_yaml/`.

## Release & deployment

- Versioning uses python-semantic-release with conventional commits on `main`: `feat:` → minor, `fix:` → patch, `BREAKING CHANGE` → major (`major_on_zero = false`). Other prefixes don't trigger a release.
- `.github/workflows/release.yaml` **builds the wheel once** and ships it twice: to PyPI (Trusted Publishing/OIDC, `pypi` environment) and into a multi-arch GHCR image (`--build-context dist=./dist`). The release job also fetches the jars once (`--build-context jars=./jars`) and attaches `spark-jars-<tag>.tar.gz` + `SHA256SUMS` to the GitHub Release. Registries can be redirected with repo variables (`PYPI_PUBLISH_URL`, `IMAGE_REGISTRY`, `IMAGE_NAME`, `RUNNER`). `ci.yaml` runs on PRs and is reused by the release workflow (`workflow_call`).
- `Dockerfile`: the `dist` and `jars` stages are overridable named contexts. Without them it builds the wheel from source and fetches the jars, so plain `docker build .` works and local changes do show up in the image. Dependencies are installed from `uv.lock` with hashes (`uv export`), not re-resolved. Java is Temurin 17 copied from `eclipse-temurin:17-jre` (`/opt/java/openjdk`, arch-neutral). No apt at all. Mirrors come in only as BuildKit secrets (`pypi_index_url`, `maven_repo_url`); base images as ARGs (`PYTHON_IMAGE`, `JAVA_IMAGE`, `UV_IMAGE`).
- Runtime image: needs no network except the catalog DB and the object store. `SPARK_LOCAL_IP=127.0.0.1`. Arbitrary UIDs work because the entrypoint appends a passwd entry (`/etc/passwd` is group-0 writable, like Spark's own K8S image); without it the JVM login fails.
- `docker-entrypoint.sh` builds the CLI command from env vars (`MODE`, `DDL_FORMAT`, `ALLOW_DROPS`, `SCHEMAS_DIR`, `JDBC_URI`, `S3_*`, `DB_*`, `SPARK_CONF`, `EXTRA_ARGS`, `SCHEMAS_GIT_SHA`). Arguments passed to `docker run` skip env validation: if the first one starts with `-` they are forwarded to the CLI (`docker run <image> --help`), otherwise they are exec'd as a command (`docker run <image> bash`). Schemas are mounted at `/schemas`.
- `examples/github-actions/deploy-schemas.yaml` is a reference consumer workflow (dry-run, then apply behind an environment gate). Consumer-specific deploy workflows don't belong in this repo.
