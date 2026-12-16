# Pilot example

- Before editing, inspect the entry module's header map, responsibility and linked tests.
- Payments use orders through the public interface. Do not import another module's internals.
- Give files domain names when splitting makes sense. Avoid `parte1`, `utils2`, `01` and names without a responsibility.
- Write comments about decisions, invariants and pitfalls. Do not narrate obvious operations.
- Preserve behavior with tests. When touching legacy code above the limit outside an emergency, characterize behavior before splitting by responsibility.
