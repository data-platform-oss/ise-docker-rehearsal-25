# Initial Architecture Spike: Iceberg Schema Evolution Strategy

## 1. Context and Problem Statement
The data platform requires a robust mechanism to manage schema evolution for Iceberg tables across multiple environments (Dev, QA, Prod). The goal is to ensure schemas are evolved reliably, auditably, and consistent with "Infrastructure as Code" best practices.

Two primary architectural patterns were evaluated to determine the most production-grade implementation:
* **Option A:** Declarative (State-Based)
* **Option B:** Imperative (Migration-Based / Flyway-style)

---

## 2. Evaluated Options

### Option A: Declarative (Desired State)
In this approach, the "source of truth" is the desired end-state of the table, defined in SQL `CREATE TABLE` statements stored in version control.

* **Mechanism:** A dedicated tool parses the desired state from Git, reads the current state from the Iceberg catalog, computes the difference (diff), and applies the necessary changes.
* **Execution:** Changes are applied via the PyIceberg library's transaction API.
* **Idempotence:** The system is inherently idempotent; running the tool multiple times with the same input results in no-ops after the first successful application.

### Option B: Imperative (Migration-Based)
This approach mimics tools like Flyway, where the source of truth is a sequence of `ALTER TABLE` statements stored in versioned files (e.g., `V1__add_col.sql`).

* **Mechanism:** The tool executes SQL statements sequentially against the target catalog using Spark SQL.
* **State Tracking:** A separate "audit history table" is required to track which scripts have been executed.
* **Execution:** Relies on Spark SQL for DDL execution.

---

## 3. Comparative Analysis

### 3.1 Transactional Safety and Atomicity
* **Option A (Winner):** PyIceberg provides native atomic transactions at the table level. An update (e.g., adding a column) is an all-or-nothing operation. There is no need for external coordination.
* **Option B (Risk):** Spark SQL DDL operations and the write to the audit history table are two separate actions. There is no native transaction spanning both systems. If the DDL succeeds but the audit write fails (or vice-versa), the system enters an inconsistent state that requires manual intervention.

### 3.2 Drift Detection
* **Option A (Winner):** Drift detection is trivial and built-in. The tool can run at any time to compare Git vs. Catalog and report discrepancies.
* **Option B (Risk):** Detecting drift requires complex parsing of Iceberg snapshots to cross-reference against the audit log.

### 3.3 Complexity Profile
The primary tradeoff between the two options lies in *where* the complexity resides.

* **Option A (Upfront Complexity):** The complexity lies in the **Diff Engine**. Correctly calculating the diff is non-trivial because it involves comparing not just columns and types, but also nested structures, partition specs, sort orders, and table properties.
* **Option B (Operational Complexity):** The complexity lies in **Runtime Coordination**. Managing the "split brain" state between the audit table and the actual table, handling partial failures, and ensuring linear execution histories introduces significant operational overhead.



---

## 4. Deep Dive: Addressing Diff Complexity
A critical concern raised during the spike was whether the complexity of building a diff engine for Option A makes it error-prone.

### 4.1 The Challenge
A `CREATE TABLE` statement contains rich metadata. The diff logic must correctly handle:
* Structural changes (Columns, Types, Nullability).
* Table configuration (Partitioning transforms, Sort orders, Properties).
* Iceberg specifics (Field ID mapping).

### 4.2 The Verdict
Despite this complexity, Option A remains superior because **the complexity is localized and testable**.
* **Testing:** The diff logic can be exhaustively unit-tested in isolation without touching a live environment.
* **Safety:** A bug in the diff logic can be caught via "Dry Run" capabilities before any change is applied.
* **Stability:** Unlike the synchronization risks of Option B (which are runtime errors), diff logic bugs are deterministic code errors that can be fixed once and deployed forever.

---

## 5. Decision and Recommendation

**Decision:** Adopt **Option A: Declarative (State-Based)** architecture.

### Rationale
1.  **Production Safety:** It eliminates the risk of "partial migrations" inherent in the Flyway-style approach where the audit log desyncs from the actual schema.
2.  **Simplicity of Operation:** It removes the need to maintain and manage a separate audit table infrastructure.
3.  **Modern Standards:** It aligns with the "Schema as Code" and "Infrastructure as Code" paradigms used by modern tools like Terraform and Kubernetes.
4.  **Cost-Benefit:** While the upfront engineering cost to build the diff engine is higher, the long-term operational cost of maintaining it is significantly lower than debugging distributed transaction failures in Option B.
