# Care MVP database migration

On an existing PostgreSQL database, apply `2026_12_02_care_mvp.sql` before starting the updated API. With the project's Docker PostgreSQL container:

```bash
docker exec -i physio_postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1' < migrations/2026_12_02_care_mvp.sql
```

For an external PostgreSQL server, run the SQL file with its normal `psql` connection parameters.

For a new database, the application creates the current tables at startup. The SQL migration preserves existing users, exercises, and workout sessions.
