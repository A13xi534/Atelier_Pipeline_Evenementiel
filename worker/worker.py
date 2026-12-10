from __future__ import annotations

import hashlib
import json
import os
import signal
from dataclasses import dataclass
from typing import Any

import boto3
from botocore.exceptions import ClientError
from prometheus_client import Counter, Histogram, start_http_server


class MissingFileError(Exception):
    pass


class InvalidMessageError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    region: str
    endpoint_url: str | None
    bucket: str
    queue_url: str
    table_name: str
    metrics_port: int = 9100
    wait_time: int = 10

    @classmethod
    def from_env(cls) -> Config:
        endpoint = os.getenv("AWS_ENDPOINT_URL") or os.getenv("FLOCI_ENDPOINT_URL")
        return cls(
            region=os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
            endpoint_url=endpoint or None,
            bucket=os.getenv("S3_BUCKET", "nova-rapports"),
            queue_url=os.getenv("SQS_QUEUE_URL", ""),
            table_name=os.getenv("DYNAMODB_TABLE", "rapports_jobs"),
            metrics_port=int(os.getenv("METRICS_PORT", "9100")),
            wait_time=int(os.getenv("SQS_WAIT_TIME", "10")),
        )


jobs_processed_total = Counter("jobs_processed_total", "Jobs traités avec succès")
jobs_failed_total = Counter("jobs_failed_total", "Jobs échoués", ["reason"])
job_processing_seconds = Histogram("job_processing_seconds", "Durée de traitement d'un job")


def compute_stats(content: bytes) -> dict[str, Any]:
    sha256 = hashlib.sha256(content).hexdigest()
    if not content:
        return {"lines": 0, "words": 0, "bytes": 0, "sha256": sha256}

    text = content.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    return {
        "lines": len(text.splitlines()),
        "words": len(text.split()),
        "bytes": len(content),
        "sha256": sha256,
    }


def _parse_body(body: str) -> tuple[str, str]:
    try:
        data = json.loads(body)
    except (TypeError, json.JSONDecodeError) as exc:
        raise InvalidMessageError("JSON invalide") from exc

    if not isinstance(data, dict):
        raise InvalidMessageError("Le message doit être un objet JSON")

    job_id = data.get("job_id")
    s3_key = data.get("s3_key") or data.get("key")
    if not isinstance(job_id, str) or not job_id:
        raise InvalidMessageError("job_id manquant")
    if not isinstance(s3_key, str) or not s3_key:
        raise InvalidMessageError("s3_key manquant")
    return job_id, s3_key


def _set_status(table: Any, job_id: str, status: str, **extra: Any) -> None:
    expr_parts = ["#st = :status"]
    names = {"#st": "status"}
    values: dict[str, Any] = {":status": status}

    for idx, (k, v) in enumerate(extra.items()):
        attr_name = f"#f{idx}"
        attr_val = f":v{idx}"
        expr_parts.append(f"{attr_name} = {attr_val}")
        names[attr_name] = k
        values[attr_val] = v

    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression="SET " + ", ".join(expr_parts),
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values,
    )


def process(message_body: str, s3_client: Any, table: Any, bucket: str) -> dict[str, Any]:
    job_id, s3_key = _parse_body(message_body)
    try:
        obj = s3_client.get_object(Bucket=bucket, Key=s3_key)
        content = obj["Body"].read()
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"NoSuchKey", "404", "NotFound"}:
            raise MissingFileError(f"Fichier absent : {s3_key}") from exc
        raise

    stats = compute_stats(content)
    _set_status(table, job_id, "DONE", **stats)
    return stats


def _delete_msg(sqs_client: Any, queue_url: str, message: dict[str, Any]) -> None:
    handle = message.get("ReceiptHandle")
    if handle and queue_url:
        sqs_client.delete_message(QueueUrl=queue_url, ReceiptHandle=handle)


def handle(message: dict[str, Any], s3_client: Any, sqs_client: Any, table: Any, cfg: Config) -> str:
    body = message.get("Body", "")
    try:
        with job_processing_seconds.time():
            process(body, s3_client=s3_client, table=table, bucket=cfg.bucket)
        jobs_processed_total.inc()
        _delete_msg(sqs_client, cfg.queue_url, message)
        return "done"
    except MissingFileError as exc:
        jobs_failed_total.labels(reason="missing_file").inc()
        try:
            job_id, _ = _parse_body(body)
            _set_status(table, job_id, "FAILED", error=str(exc))
        except InvalidMessageError:
            pass
        _delete_msg(sqs_client, cfg.queue_url, message)
        return "failed"
    except InvalidMessageError:
        jobs_failed_total.labels(reason="invalid_message").inc()
        return "retry"
    except Exception:
        jobs_failed_total.labels(reason="error").inc()
        return "retry"


def _build_clients(cfg: Config) -> tuple[Any, Any, Any]:
    kwargs: dict[str, Any] = {"region_name": cfg.region}
    if cfg.endpoint_url:
        kwargs["endpoint_url"] = cfg.endpoint_url
    return (
        boto3.client("s3", **kwargs),
        boto3.client("sqs", **kwargs),
        boto3.resource("dynamodb", **kwargs),
    )


def run_loop(cfg: Config | None = None) -> None:
    config = cfg or Config.from_env()
    stop = False

    def _on_sigterm(_signum: int, _frame: Any) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _on_sigterm)
    signal.signal(signal.SIGINT, _on_sigterm)

    start_http_server(config.metrics_port)
    s3_client, sqs_client, ddb = _build_clients(config)
    table = ddb.Table(config.table_name)

    while not stop:
        resp = sqs_client.receive_message(
            QueueUrl=config.queue_url,
            MaxNumberOfMessages=5,
            WaitTimeSeconds=config.wait_time,
        )
        for msg in resp.get("Messages", []):
            handle(msg, s3_client=s3_client, sqs_client=sqs_client, table=table, cfg=config)
            if stop:
                break


if __name__ == "__main__":
    run_loop()