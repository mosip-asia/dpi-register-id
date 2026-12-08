#!/usr/bin/env bash
# Generic entrypoint for MOSIP 1.2.0.1 Java services.
# Loads override .properties files as -D system properties (so they outrank
# application-default.properties inside the jar) and execs java.
set -euo pipefail

xms="${MOSIP_JAVA_XMS:-256m}"
xmx="${MOSIP_JAVA_XMX:-900m}"
loader_path="${MOSIP_LOADER_PATH:-/home/mosip/additional_jars/}"
config_names="${MOSIP_SPRING_CONFIG_NAMES:-application}"
profile="${MOSIP_SPRING_PROFILE:-default}"
jar_path="${MOSIP_JAR:?MOSIP_JAR is required}"

java_args=(
  "-XX:-UseContainerSupport"
  "-Xms${xms}"
  "-Xmx${xmx}"
  "-Dloader.path=${loader_path}"
  "-Dspring.cloud.config.enabled=${MOSIP_SPRING_CLOUD_CONFIG_ENABLED:-false}"
  "-Dspring.config.name=${config_names}"
  "-Dspring.config.additional-location=file:/config/"
  "-Dspring.profiles.active=${profile}"
)

if [ -n "${MOSIP_SERVER_PORT:-}" ]; then
  java_args+=("-Dserver.port=${MOSIP_SERVER_PORT}")
fi

if [ -n "${MOSIP_SPRING_CLOUD_CONFIG_URI:-}" ]; then
  java_args+=("-Dspring.cloud.config.uri=${MOSIP_SPRING_CLOUD_CONFIG_URI}")
fi

if [ -n "${MOSIP_SPRING_CLOUD_CONFIG_LABEL:-}" ]; then
  java_args+=("-Dspring.cloud.config.label=${MOSIP_SPRING_CLOUD_CONFIG_LABEL}")
fi

if [ -n "${MOSIP_SPRING_CLOUD_CONFIG_NAME:-}" ]; then
  java_args+=("-Dspring.cloud.config.name=${MOSIP_SPRING_CLOUD_CONFIG_NAME}")
fi

expand_env_vars() {
  local value="$1"
  while [[ "$value" =~ \$\{([A-Za-z_][A-Za-z0-9_]*)\} ]]; do
    local var_name="${BASH_REMATCH[1]}"
    if [ "${!var_name+x}" = "x" ]; then
      local replacement="${!var_name}"
      value="${value//\$\{${var_name}\}/${replacement}}"
    else
      break
    fi
  done
  printf '%s' "$value"
}

if [ -n "${MOSIP_OVERRIDE_FILES:-}" ]; then
  IFS=':' read -ra files <<< "${MOSIP_OVERRIDE_FILES}"
  for f in "${files[@]}"; do
    [ -f "$f" ] || continue
    while IFS= read -r line || [ -n "$line" ]; do
      line="${line%$'\r'}"
      case "$line" in ''|'#'*) continue ;; esac
      key="${line%%=*}"
      val="${line#*=}"
      val="$(expand_env_vars "$val")"
      java_args+=("-D${key}=${val}")
    done < "$f"
  done
fi

exec java "${java_args[@]}" -jar "${jar_path}"
