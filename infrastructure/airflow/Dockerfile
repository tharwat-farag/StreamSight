FROM apache/airflow:2.10.5-python3.12

USER airflow

COPY --chown=airflow:root requirements-airflow.txt /opt/airflow/requirements-airflow.txt
RUN pip install --no-cache-dir -r /opt/airflow/requirements-airflow.txt

ENV PYTHONPATH=/opt/airflow/project
