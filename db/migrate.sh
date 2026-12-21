#!/bin/sh
# Run against the dedicated course database as its bootstrap owner.
set -eu
cd /course/db
: "${PGUSER:?}" "${PGDATABASE:?}" "${PGHOST:?}" "${PGPASSWORD:?}"
: "${SEARCH_PASSWORD:?}" "${INGEST_PASSWORD:?}"
if [ "$PGPASSWORD" = "$SEARCH_PASSWORD" ] || [ "$SEARCH_PASSWORD" = "$INGEST_PASSWORD" ] ||
   [ "$PGPASSWORD" = "$INGEST_PASSWORD" ]; then
    echo 'The three course logins require distinct passwords.' >&2
    exit 1
fi
export PGCONNECT_TIMEOUT=5
digest=$(sha256sum migrations/005_stores.sql | cut -d' ' -f1)
# psql \password hashes client-side. Run without a controlling terminal so
# credentials are read only from this pipe, never arguments or SQL literals.
printf '%s\n' "$SEARCH_PASSWORD" "$SEARCH_PASSWORD" "$INGEST_PASSWORD" "$INGEST_PASSWORD" |
    setsid --wait psql -X -q -v ON_ERROR_STOP=1 -v migration_sha="$digest" -f migrate.sql
