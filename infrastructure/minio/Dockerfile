# Multi-stage reproducible build of MinIO from official source repository:
#   https://github.com/minio/minio
#
# Pinned release:
#   Tag:    RELEASE.2025-09-07T16-13-09Z (tag object: 01ce918d8279a20e4706b96a64396146894adee4)
#   Commit: 07c3a429bfed433e49018cb0f78a52145d4bedeb
#
# Build command:
#   docker build -t streamsight-minio:RELEASE.2025-09-07T16-13-09Z infrastructure/minio

FROM golang:1.24.2-alpine3.21 AS builder

ARG MINIO_VERSION=RELEASE.2025-09-07T16-13-09Z
ARG MINIO_COMMIT=07c3a429bfed433e49018cb0f78a52145d4bedeb

RUN apk add --no-cache git ca-certificates

WORKDIR /src
RUN git clone --depth 1 --branch "${MINIO_VERSION}" https://github.com/minio/minio.git . && \
    ACTUAL_COMMIT="$(git rev-parse HEAD)" && \
    if [ "${ACTUAL_COMMIT}" != "${MINIO_COMMIT}" ]; then \
        echo "Commit mismatch: expected ${MINIO_COMMIT}, got ${ACTUAL_COMMIT}" >&2; \
        exit 1; \
    fi

# Build static binary with official MinIO version metadata ldflags.
RUN CGO_ENABLED=0 GOOS=linux go build \
    -trimpath \
    -tags kqueue \
    -ldflags "-s -w \
        -X github.com/minio/minio/cmd.Version=${MINIO_VERSION} \
        -X github.com/minio/minio/cmd.ReleaseTag=${MINIO_VERSION} \
        -X github.com/minio/minio/cmd.CommitID=${MINIO_COMMIT} \
        -X github.com/minio/minio/cmd.ShortCommitID=$(echo ${MINIO_COMMIT} | cut -c1-12)" \
    -o /out/minio .

FROM alpine:3.21

ARG MINIO_VERSION=RELEASE.2025-09-07T16-13-09Z
ARG MINIO_COMMIT=07c3a429bfed433e49018cb0f78a52145d4bedeb

LABEL org.opencontainers.image.title="streamsight-minio" \
      org.opencontainers.image.source="https://github.com/minio/minio" \
      org.opencontainers.image.version="${MINIO_VERSION}" \
      org.opencontainers.image.revision="${MINIO_COMMIT}"

RUN apk add --no-cache ca-certificates curl && \
    addgroup -g 10001 -S minio && \
    adduser -u 10001 -S -G minio -h /data minio && \
    mkdir -p /data && \
    chown -R minio:minio /data

COPY --from=builder /out/minio /usr/local/bin/minio

USER minio:minio
VOLUME ["/data"]
EXPOSE 9000 9001

ENTRYPOINT ["/usr/local/bin/minio"]
CMD ["server", "/data", "--address", ":9000", "--console-address", ":9001"]
