# FitLife Hub database (Docker)

Easy way to start the database server directly in localhost for debugging the frontend.

Any OS can run this but needs **Docker Desktop** **installed** and **running**.
for MacOS with Apple Silicon: enable Rosetta emulation in Docker Desktop settings.

Run these inside `docker/`:

| Action | Command |
|---|---|
| Start | `docker compose up -d` |
| Watch the build | `docker compose logs -f db` (wait for `DATABASE READY`) |
| Rebuild after editing SQL | `docker compose restart` |
| Remove | `docker compose down` |

Every start **drops and rebuilds** the database.

How to connect: server `localhost,1433`, user `sa`, password `FitLife@2026`, database `FitLifeHub`, trust server certificate.

Port 1433 already taken? : create `docker/.env` with `FITLIFE_PORT=14333`.

These relies on the `Database_Scripts/` for schema, any changes to it require you to rebuild the container.

Cannot connect to the docker API? : You need docker running in the background.

Check the connection with this command.

    docker exec fitlife-db /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -P "FitLife@2026" -C -d FitLifeHub -Q "SELECT COUNT(*) FROM HOA_DON"

Expected: 80000.
