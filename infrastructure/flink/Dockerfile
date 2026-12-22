FROM flink:1.20.1-scala_2.12-java17

# Install Python 3 (Ubuntu 22.04 ships Python 3.10, supported by PyFlink 1.20.1)
# and curl for downloading the compatible Kafka SQL connector JAR.
RUN apt-get update -y && \
    apt-get install -y --no-install-recommends \
        python3 \
        python3-pip \
        python3-dev \
        build-essential \
        curl \
        ca-certificates && \
    ln -sf /usr/bin/python3 /usr/bin/python && \
    rm -rf /var/lib/apt/lists/*

# Install PyFlink matching the exact Flink runtime version.
RUN pip3 install --no-cache-dir apache-flink==1.20.1

# Install the shaded Kafka connector JAR compatible with Flink 1.20.
ARG KAFKA_CONNECTOR_VERSION=3.4.0-1.20
RUN curl -fsSL \
    "https://repo1.maven.org/maven2/org/apache/flink/flink-sql-connector-kafka/${KAFKA_CONNECTOR_VERSION}/flink-sql-connector-kafka-${KAFKA_CONNECTOR_VERSION}.jar" \
    -o "/opt/flink/lib/flink-sql-connector-kafka-${KAFKA_CONNECTOR_VERSION}.jar"

ENV PYTHONPATH=/opt/flink/usrlib
