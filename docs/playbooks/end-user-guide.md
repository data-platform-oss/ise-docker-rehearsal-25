# Iceberg Schema Evolution: End-User Playbook

This guide explains how to define, manage, and evolve your data platform schemas (Databases and Tables) using the **Iceberg Schema Evolution Tool**.

Instead of writing complex migration scripts (like adding columns one by one), you simply **declare the desired state** of your schema. The tool automatically calculates the necessary changes to update your target catalog.

---

## 1. How to Define Schemas

You can define your schemas in two formats: **SQL** or **YAML**.

### Option A: Using SQL (Recommended for SQL Users)

If you are comfortable with SQL, simply write standard `CREATE` statements. 

* **Key Rule:** You only need to write `CREATE DATABASE` and `CREATE TABLE` statements. The tool interprets these as the "final desired state."
* **No Migrations:** You do **not** need to write `ALTER TABLE` statements. If you add a column to your `CREATE` statement, the tool effectively runs the `ALTER` for you during deployment.

#### Example: Database Definition (`sales_db.sql`)
```sql
CREATE DATABASE sales_db
WITH DBPROPERTIES (
    'contact_team' = 'sales-analytics-team',
    'classification' = 'internal'
);
```

#### Example: Table Definition (`orders_table.sql`)
```sql
CREATE TABLE sales_db.orders (
    order_id BIGINT COMMENT 'Unique identifier for the order',
    customer_id BIGINT,
    order_amount DECIMAL(10, 2),
    order_date DATE,
    status STRING
)
USING iceberg
PARTITIONED BY (days(order_date))
TBLPROPERTIES (
    'write.format.default' = 'parquet'
);
```

---

### Option B: Using YAML (Structured & Validation Friendly)

YAML files are excellent for automation and strict validation. If you choose YAML, your files must comply with strict JSON schemas.

#### 1. Database Definition Example
**File:** `sales_db.yaml`
```yaml
kind: Database
database_name: sales_db
comment: "Primary database for sales analytics"
properties:
  contact_team: "sales-analytics-team"
  classification: "internal"
```

#### 2. Table Definition Example
**File:** `orders.yaml`
```yaml
kind: Table
database_name: sales_db
table_name: orders
format: iceberg
columns:
  - name: order_id
    type: long
    comment: "Unique identifier for the order"
    nullable: false
  - name: customer_id
    type: long
  - name: order_amount
    type: decimal(10, 2)
  - name: order_date
    type: date
  - name: status
    type: string
partitioning:
  - "days(order_date)"
properties:
  write.format.default: "parquet"
```

> **Note:** For complex partitioning transforms (e.g., `bucket(16, id)`) or types, refer to the official [Iceberg Spec](https://iceberg.apache.org/spec/).

---

## 2. File Organization & Naming

Unlike traditional migration tools (e.g., Flyway or Liquibase), **file naming and order do not matter.**

* **No Version Numbers:** You don't need prefixes like `V1__create_table.sql` or `V2__add_column.sql`.
* **Any Structure:** You can organize files by domain, layer, or flat in one folder.
* **Two-Pass Loading:** The tool automatically reads all files first to build a complete picture of your schema before applying changes. This means you can define a table in a file that is read "before" its database definition file without errors.

**Example Structure 1:**
```text
schemas/
  ├── sales/
  │   ├── sales_db.sql
  │   ├── orders.sql
  │   └── customers.sql
  └── inventory/
      ├── inventory_db.sql
      └── products.sql
```
**Example Structure 2:**
```text
schemas/
  ├── bronze/
  │   ├── bronze_db.yaml
  │   ├── example_table1.yaml
  │   └── example_table2.yaml
  ├── silver/
  │   ├── silver_db.yaml
  │   └── example_table3.yaml
  └── gold/
      ├── gold_db.yaml
      └── example_table4.yaml
```

---

## 3. Schema Repository Strategy (CI/CD)

To avoid duplication and ensure version control, we recommend keeping your schema definitions in a single Git repository (e.g., monorepo-like `data-platform` that also has workflow orchestration logic, like Airflow, Spark code etc OR dedicated repo for schemas `data-platform-schemas`).

### How It Works in CI/CD

1.  **Central Repo:** Store all your `.yaml` or `.sql` files in one repository.
2.  **No Duplication:** Your data pipeline code (Airflow DAGs, dbt models, Spark jobs) does not need to duplicate these DDLs.
3.  **Deployment:** When you want to deploy changes:
    * The CI pipeline checks out the specific **Commit**, **Branch**, or **Tag** of the schema repo you want to deploy.
    * It then points the Schema Evolution Tool to that checked-out folder.

**Example CI Command:**
```bash
# 1. Checkout schemas
git clone <https://your-org-url/path/to/data-platform.git) schemas_repo
cd schemas_repo && git checkout release/v1.2

# 2. Run Evolution Tool pointing to the checked-out folder
iceberg-schema-evolution \
  --schemas-dir ./schemas_repo/src \
  --target-catalog-name prod \
  --mode apply \
  jdbc ...
```

---

## 4. Cheat Sheet: Validation Rules (YAML)

If you use YAML, your files are validated against strict JSON schemas.

Below are examples of the basic validation rules, for a complete schema definition check:
1. [Databases schema](../iceberg_schema_evolution/catalogs/local/file_loader/yaml_schema_files/yaml_schema_definitions/db_yaml_schema_def.json)
2. [Tables schema](../iceberg_schema_evolution/catalogs/local/file_loader/yaml_schema_files/yaml_schema_definitions/table_yaml_schema.json)

### Database Rules
* **Required Fields:**
    * `kind`: Must be exactly `"Database"`.
    * `database_name`: Must contain only lowercase letters, numbers, and underscores (`^[a-z0-9_]+$`).
* **Optional Fields:**
    * `location`: S3 path (e.g., `s3://bucket/db`).
    * `comment`: Description string.
    * `properties`: Key-value pairs for database properties.



### Table Rules
* **Required Fields:**
    * `kind`: Must be exactly `"Table"`.
    * `database_name`: String.
    * `table_name`: String.
    * `format`: Must be `"iceberg"`.
    * `columns`: A list of column objects (at least one).
* **Column Object:**
    * `name` (Required): Column name.
    * `type` (Required): Data type (e.g., `int`, `long`, `string`, `timestamp`).
    * `comment` (Optional): Description.
    * `nullable` (Optional): Boolean (defaults to `true`).
* **Optional Fields:**
    * `partitioning`: List of strings (e.g., `["days(ts)", "category"]`).
    * `sort_order`: List of strings for data layout optimization.
    * `properties`: Key-value pairs for table configuration.
