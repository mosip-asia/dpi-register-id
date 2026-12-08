# Multi-stage Docker build for the Keycloak face-login SPI plugin (Java 11 / Keycloak 16.1.1).
# Build context is the repository root (.).
#
# Export compiled JAR to dist/:
#   docker build -f docker/keycloak/Dockerfile --target artifact --output type=local,dest=dist .

FROM maven:3.9-eclipse-temurin-11 AS builder

ARG BUILD_VERSION=0.0.0-dev

WORKDIR /build

COPY keycloak/face-login/pom.xml .
RUN mvn -B -q dependency:go-offline

COPY keycloak/face-login/src ./src
RUN mvn -B -q -Dplugin.version="${BUILD_VERSION}" test package

FROM scratch AS artifact

COPY --from=builder /build/target/register-id-face-login.jar /register-id-face-login.jar
