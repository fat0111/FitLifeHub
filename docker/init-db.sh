#!/bin/bash
# Start SQL Server, then rebuild FitLifeHub from /scripts on every container start.
SQLSERVR=${SQLSERVR:-/opt/mssql/bin/sqlservr}
SQLCMD=${SQLCMD:-/opt/mssql-tools18/bin/sqlcmd}
SCRIPTS=${SCRIPTS:-/scripts}
READY=${READY:-/tmp/db-ready}

rm -f "$READY"
"$SQLSERVR" &
PID=$!
trap 'kill -TERM $PID 2>/dev/null; wait $PID; exit 0' TERM INT

sql() { "$SQLCMD" -S localhost -U sa -P "$MSSQL_SA_PASSWORD" -C -b "$@"; }

echo "[init] Waiting for SQL Server..."
until [ "$(sql -l 2 -h -1 -W -Q 'SET NOCOUNT ON; SELECT COUNT(*) FROM sys.databases WHERE state <> 0' 2>/dev/null | tr -d '[:space:]')" = "0" ]; do
    kill -0 $PID 2>/dev/null || { echo "[init] SQL Server stopped during startup."; exit 1; }
    sleep 2
done

build() {
    shopt -s nullglob
    local files=("$SCRIPTS"/[0-9][0-9]_*.sql)
    [ ${#files[@]} -gt 0 ] || { echo "[init] No scripts found in $SCRIPTS"; return 1; }
    for f in "${files[@]}"; do
        echo "[init] Running ${f##*/}"
        # -I: QUOTED_IDENTIFIER ON (filtered indexes), -f 65001: UTF-8 Vietnamese text
        sql -I -f 65001 -i "$f" || { echo "[init] FAILED at ${f##*/} (see error above)"; return 1; }
    done
}

if build; then
    touch "$READY"
    echo "[init] DATABASE READY"
else
    echo "[init] Database is incomplete. Fix the script, then: docker compose restart"
fi

wait $PID
