# Multi-stage Docker builds for real MOSIP 1.2.0.1 local Compose services and init jobs.
# Build context is the repository root (.).

FROM alpine:3.20 AS assets

RUN apk add --no-cache curl tar ca-certificates

WORKDIR /assets

RUN set -eu; \
    MAVEN="https://repo1.maven.org/maven2/io/mosip"; \
    mkdir -p jars biosdk-jars config/id-repository/default/1.1.2 db_scripts seed; \
    curl -fsSL -o jars/kernel-auth-adapter.jar          "${MAVEN}/kernel/kernel-auth-adapter/1.2.0.1/kernel-auth-adapter-1.2.0.1.jar"; \
    curl -fsSL -o jars/kernel-ref-idobjectvalidator.jar "${MAVEN}/kernel/kernel-ref-idobjectvalidator/1.2.0.1/kernel-ref-idobjectvalidator-1.2.0.1.jar"; \
    curl -fsSL -o jars/biosdk-client.jar                "${MAVEN}/biosdk/biosdk-client/1.2.0.1/biosdk-client-1.2.0.1-jar-with-dependencies.jar"; \
    curl -fsSL -o biosdk-jars/mock-sdk.jar              "${MAVEN}/mock/sdk/mock-sdk/1.2.0.1/mock-sdk-1.2.0.1-jar-with-dependencies.jar"; \
    \
    mkdir -p /tmp/mosip-config; \
    curl -fsSL "https://codeload.github.com/mosip/mosip-config/tar.gz/v1.2.0.1" \
      | tar -xz -C /tmp/mosip-config --strip-components=1; \
    for f in application-default.properties id-repository-default.properties kernel-default.properties; do \
      cp "/tmp/mosip-config/${f}" "config/${f}"; \
    done; \
    sed -i 's/^mosip.kernel.pdf_owner_password=.*/mosip.kernel.pdf_owner_password=local-test-only/' config/application-default.properties; \
    sed -i 's#^mosip.service.end-points=.*#mosip.service.end-points=/**/actuator/**,/**/swagger-ui/**,/**/v3/api-docs/**#' config/kernel-default.properties; \
    for f in /tmp/mosip-config/*.json /tmp/mosip-config/*.xsd /tmp/mosip-config/*.mvel /tmp/mosip-config/*.xml; do \
      [ -f "$f" ] || continue; \
      cp "$f" config/; \
      cp "$f" config/id-repository/default/1.1.2/; \
    done; \
    rm -rf /tmp/mosip-config; \
    \
    mkdir -p /tmp/idrepo /tmp/admin /tmp/keymgr /tmp/commons; \
    curl -fsSL "https://codeload.github.com/mosip/id-repository/tar.gz/release-1.2.0.1" \
      | tar -xz -C /tmp/idrepo --strip-components=1; \
    cp -r /tmp/idrepo/db_scripts/mosip_idrepo /tmp/idrepo/db_scripts/mosip_idmap db_scripts/; \
    rm -rf /tmp/idrepo; \
    \
    curl -fsSL "https://codeload.github.com/mosip/admin-services/tar.gz/release-1.2.0.1" \
      | tar -xz -C /tmp/admin --strip-components=1; \
    cp -r /tmp/admin/db_scripts/mosip_master db_scripts/; \
    rm -rf /tmp/admin; \
    \
    curl -fsSL "https://codeload.github.com/mosip/keymanager/tar.gz/v1.2.0.1" \
      | tar -xz -C /tmp/keymgr --strip-components=1; \
    cp -r /tmp/keymgr/db_scripts/mosip_keymgr db_scripts/; \
    rm -rf /tmp/keymgr; \
    \
    curl -fsSL "https://codeload.github.com/mosip/commons/tar.gz/v1.2.0.1" \
      | tar -xz -C /tmp/commons --strip-components=1; \
    cp -r /tmp/commons/db_scripts/mosip_kernel db_scripts/; \
    rm -rf /tmp/commons; \
    \
    curl -fsSL -o seed/identity_schema.xlsx \
      "https://raw.githubusercontent.com/mosip/mosip-data/v1.2.0.1/mosip_master/xlsx/identity_schema.xlsx"; \
    chmod -R a+rX /assets


FROM python:3.12-alpine AS config-files

COPY --from=assets /assets/config /srv
COPY docker/mosip/config/*.properties /srv/
COPY docker/mosip/config-server.py /usr/local/bin/config-server.py

EXPOSE 8000
CMD ["python3", "/usr/local/bin/config-server.py"]


FROM postgres:15-alpine AS db-init

RUN apk add --no-cache python3 py3-openpyxl bash

COPY --from=assets /assets/db_scripts /opt/mosip/db_scripts
COPY --from=assets /assets/seed/identity_schema.xlsx /opt/mosip/seed/identity_schema.xlsx
COPY src/register_id/identity_schema.py /opt/mosip/register_id/identity_schema.py
COPY src/register_id/tests/fixtures/identity-required.json /opt/mosip/register_id/identity-required.json
COPY docker/mosip/init/build-schema-sql.py /opt/mosip/init/build-schema-sql.py
COPY docker/mosip/init/db-init.sh /opt/mosip/init/db-init.sh

RUN chmod +x /opt/mosip/init/db-init.sh
ENTRYPOINT ["/bin/bash", "/opt/mosip/init/db-init.sh"]


FROM python:3.12-alpine AS init-python

RUN pip install --no-cache-dir requests

COPY docker/mosip/init/keycloak-init.py /opt/mosip/init/keycloak-init.py
COPY docker/mosip/init/keymanager-init.py /opt/mosip/init/keymanager-init.py


FROM mosipid/biosdk-server:1.2.0.1 AS biosdk

COPY --from=assets --chown=1001:1001 /assets/biosdk-jars/mock-sdk.jar /home/mosip/additional_jars/mock-sdk.jar

ENTRYPOINT [ \
  "java", "-XX:-UseContainerSupport", "-Xms256m", "-Xmx768m", \
  "-Dloader.path=/home/mosip/additional_jars/", \
  "-Dspring.cloud.config.enabled=false", \
  "-Dbiosdk_bioapi_impl=io.mosip.mock.sdk.impl.SampleSDKV2", \
  "-jar", "/home/mosip/biosdk-services.jar" \
]


FROM mosipid/kernel-masterdata-service:1.2.0.1 AS masterdata

USER root
COPY --from=assets --chown=1001:1001 /assets/jars/kernel-auth-adapter.jar /home/mosip/additional_jars/kernel-auth-adapter.jar
COPY --from=assets --chown=1001:1001 /assets/config /config
COPY --chown=1001:1001 docker/mosip/config/local.properties docker/mosip/config/local-kernel.properties /config/
COPY docker/mosip/run-java.sh /usr/local/bin/run-java.sh
RUN chmod 0755 /usr/local/bin/run-java.sh
USER 1001

ENTRYPOINT ["/usr/local/bin/run-java.sh"]


FROM mosipid/kernel-keymanager-service:1.2.0.1 AS keymanager

USER root
COPY --from=assets --chown=1001:1001 /assets/jars/kernel-auth-adapter.jar /home/mosip/additional_jars/kernel-auth-adapter.jar
COPY --from=assets --chown=1001:1001 /assets/config /config
COPY --chown=1001:1001 docker/mosip/config/local.properties docker/mosip/config/local-kernel.properties docker/mosip/config/local-keymanager.properties /config/
COPY docker/mosip/run-java.sh /usr/local/bin/run-java.sh
RUN mkdir -p /keystore && chown 1001:1001 /keystore && chmod 0755 /usr/local/bin/run-java.sh
USER 1001

ENTRYPOINT ["/usr/local/bin/run-java.sh"]


FROM mosipid/kernel-idgenerator-service:1.2.0.1 AS idgenerator

USER root
COPY --from=assets --chown=1001:1001 /assets/jars/kernel-auth-adapter.jar /home/mosip/additional_jars/kernel-auth-adapter.jar
COPY --from=assets --chown=1001:1001 /assets/config /config
COPY --chown=1001:1001 docker/mosip/config/local.properties docker/mosip/config/local-kernel.properties docker/mosip/config/local-idgenerator.properties /config/
COPY docker/mosip/run-java.sh /usr/local/bin/run-java.sh
RUN chmod 0755 /usr/local/bin/run-java.sh
USER 1001

ENTRYPOINT ["/usr/local/bin/run-java.sh"]


FROM mosipid/id-repository-identity-service:1.2.0.1 AS idrepo

USER root
COPY --from=assets --chown=1001:1001 /assets/jars/ /home/mosip/additional_jars/
COPY --from=assets --chown=1001:1001 /assets/config /config
COPY --chown=1001:1001 docker/mosip/config/local.properties /config/
COPY docker/mosip/run-java.sh /usr/local/bin/run-java.sh
RUN chmod 0755 /usr/local/bin/run-java.sh
USER 1001

ENTRYPOINT ["/usr/local/bin/run-java.sh"]
