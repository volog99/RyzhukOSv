# Graph Engineering and Dynamic Workflow

Graph Engineering models each mission as a dependency DAG derived from canonical Work Orders. It provides topological execution layers, critical-path analysis and downstream impact analysis.

Dynamic Workflow can change that DAG at runtime through normal Work Orders: branch, retry and review follow-ups. New nodes inherit the source constraints, parent reference and dependency edge.

## Rules
- Work Orders remain the single source of truth.
- Graphs must be acyclic and cannot contain dangling dependencies.
- Dynamic branches are bounded per signal.
- Agents never mutate the graph directly; the workflow controller applies validated changes.
- The Scheduler consumes resulting dependencies automatically.
- Large reasoning state remains in artifacts/checkpoints, not graph nodes.
