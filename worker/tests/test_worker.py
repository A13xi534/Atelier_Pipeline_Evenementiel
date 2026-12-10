import hashlib
import json

import boto3
from moto import mock_aws

from worker.worker import Config, compute_stats, handle, jobs_failed_total, jobs_processed_total


def test_compute_stats():
    assert compute_stats(b"")["lines"] == 0
    assert compute_stats(b"")["words"] == 0
    assert compute_stats(b"")["bytes"] == 0

    raw = "Salut tout le monde\r\nDeuxième ligne\r\n".encode("utf-8")
    stats = compute_stats(raw)
    assert stats["lines"] == 2
    assert stats["words"] == 6
    assert stats["bytes"] == len(raw)
    assert stats["sha256"] == hashlib.sha256(raw).hexdigest()


@mock_aws
def test_handle_success_and_missing_and_invalid():
    region = "us-east-1"
    bucket = "nova-rapports"
    table_name = "rapports_jobs"

    s3 = boto3.client("s3", region_name=region)
    sqs = boto3.client("sqs", region_name=region)
    ddb = boto3.resource("dynamodb", region_name=region)

    s3.create_bucket(Bucket=bucket)
    queue_url = sqs.create_queue(QueueName="rapports")["QueueUrl"]
    table = ddb.create_table(
        TableName=table_name,
        KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )

    cfg = Config(region=region, endpoint_url=None, bucket=bucket, queue_url=queue_url, table_name=table_name)

    # 1. Succès
    s3.put_object(Bucket=bucket, Key="k1.txt", Body=b"un deux trois")
    table.put_item(Item={"job_id": "j1", "status": "PENDING"})
    sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps({"job_id": "j1", "s3_key": "k1.txt"}))
    m1 = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=1)["Messages"][0]

    before_ok = jobs_processed_total._value.get()
    assert handle(m1, s3, sqs, table, cfg) == "done"
    assert jobs_processed_total._value.get() == before_ok + 1
    assert table.get_item(Key={"job_id": "j1"})["Item"]["status"] == "DONE"

    # 2. Fichier absent -> FAILED
    table.put_item(Item={"job_id": "j2", "status": "PENDING"})
    sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps({"job_id": "j2", "s3_key": "absent.txt"}))
    m2 = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=1)["Messages"][0]

    before_fail = jobs_failed_total.labels(reason="missing_file")._value.get()
    assert handle(m2, s3, sqs, table, cfg) == "failed"
    assert jobs_failed_total.labels(reason="missing_file")._value.get() == before_fail + 1
    assert table.get_item(Key={"job_id": "j2"})["Item"]["status"] == "FAILED"

    # 3. Message illisible -> retry (non supprimé)
    sqs.send_message(QueueUrl=queue_url, MessageBody="pas-du-json")
    m3 = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=1)["Messages"][0]
    assert handle(m3, s3, sqs, table, cfg) == "retry"