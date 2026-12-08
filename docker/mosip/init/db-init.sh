#!/usr/bin/env bash
# Idempotent DB initialization for MOSIP 1.2.0.1:
#   mosip_idrepo, mosip_idmap, mosip_master, mosip_keymgr, mosip_kernel
# plus 1000 UIN salts and the register-id identity schema.
set -euo pipefail

export PGHOST="${POSTGRES_HOST:?POSTGRES_HOST is required}"
export PGPORT="${POSTGRES_PORT:-5432}"
export PGUSER="${POSTGRES_USER:?POSTGRES_USER is required}"
export PGPASSWORD="${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is required}"

MOSIP_PW="${IDREPO_DB_PASSWORD:?IDREPO_DB_PASSWORD is required}"
DB_SCRIPTS="/opt/mosip/db_scripts"

echo "== Creating MOSIP databases (if missing)"
for d in mosip_idrepo mosip_idmap mosip_master mosip_keymgr mosip_kernel; do
  echo "== $d"
  if [ ! -d "${DB_SCRIPTS}/${d}" ]; then
    echo "   missing scripts directory ${DB_SCRIPTS}/${d}" >&2
    exit 1
  fi
  if psql -d postgres -At -c "select 1 from pg_database where datname='${d}'" | grep -q 1; then
    echo "   already exists, skipping create"
    continue
  fi
  (
    cd "${DB_SCRIPTS}/${d}"
    psql -q -d postgres -v ON_ERROR_STOP=1 -f role_dbuser.sql -v dbuserpwd="'${MOSIP_PW}'"
    psql -q -d postgres -v ON_ERROR_STOP=1 -f db.sql
    psql -q -d postgres -v ON_ERROR_STOP=1 -f ddl.sql
    psql -q -d postgres -v ON_ERROR_STOP=1 -f grants.sql
    if [ "${d}" = "mosip_keymgr" ] && [ -f dml.sql ]; then
      psql -q -d postgres -v ON_ERROR_STOP=1 -f dml.sql
    fi
  ) >/dev/null
  echo "   created"
done

echo "== Ensuring UIN salts (ids 0-999)"
for pair in mosip_idrepo:idrepo mosip_idmap:idmap; do
  d="${pair%%:*}"
  s="${pair##*:}"
  for t in uin_hash_salt uin_encrypt_salt; do
    psql -q -d "${d}" -v ON_ERROR_STOP=1 -c \
      "insert into ${s}.${t} (id, salt, cr_by, cr_dtimes)
       select g, substr(md5(random()::text || clock_timestamp()::text), 1, 32), 'compose-db-init', now()
       from generate_series(0,999) g on conflict (id) do nothing;"
    count="$(psql -d "${d}" -At -c "select count(*) from ${s}.${t}")"
    echo "   ${d}.${t}: ${count} rows"
  done
done

echo "== Loading identity schema into mosip_master"
python3 /opt/mosip/init/build-schema-sql.py \
  /opt/mosip/seed/identity_schema.xlsx \
  /opt/mosip/register_id/identity_schema.py \
  /opt/mosip/register_id/identity-required.json \
  /tmp/identity_schema.sql
psql -q -d mosip_master -v ON_ERROR_STOP=1 -f /tmp/identity_schema.sql
rows="$(psql -d mosip_master -At -c "select count(*) from master.identity_schema")"
echo "   mosip_master.identity_schema rows: ${rows}"
