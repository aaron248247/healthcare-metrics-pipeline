"""
drive_sync copier -- copy one Drive file to S3 in parts, resuming across Lambda invocations.

Triggered by SQS (batch size 1). Each message names a job in DynamoDB that the planner created.
The job row is the checkpoint: the S3 multipart upload id and the next part / byte offset.

One invocation:
  1. read the job (strongly consistent). COMPLETE -> nothing to do (a duplicate message).
  2. first time only: start an S3 multipart upload and record its id
     (conditional write, so two copiers can never start two uploads for one job).
  3. loop: download the next PART_MB bytes from Drive with an HTTP Range request, upload them
     as part N (S3 checks a SHA-256 checksum per part), then advance the checkpoint with a
     conditional write that only succeeds if next_part is still N. A duplicate copier that
     loses that race stops; re-uploading part N is harmless because S3 just replaces it.
  4. before each part, if time is short: send a "continue" message for the same job and exit
     cleanly. The next invocation resumes at the saved offset. This is how one file can take
     longer than Lambda's 15-minute limit.
  5. after the last part: list the parts from S3, complete the upload (only then does the object
     appear, so Snowpipe never sees half a file), check the size against Drive's, mark COMPLETE.

A real failure (exception) is retried by SQS; after 3 receives the message goes to the
dead-letter queue. "Continue" messages are new messages, so resuming never counts as a failure.

Environment variables
  BUCKET           S3 bucket, e.g. hc-metrics-lake
  JOBS_TABLE       DynamoDB table, e.g. drive_sync_jobs
  COPY_QUEUE_URL   this function's own SQS queue (for continue messages)
  PART_MB          part size in MB, default 64 (S3 minimum is 5)
  TIME_BUDGET_S    max seconds of copying per invocation, default 780 (13 min).
                   Set it low (e.g. 20) with PART_MB=8 to watch a file resume across invocations.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

from lambda_function import drive_session, read_range

log = logging.getLogger()
log.setLevel(logging.INFO)

PART_BYTES = max(5, int(os.environ.get("PART_MB", "64"))) * 1024 * 1024
TIME_BUDGET_S = int(os.environ.get("TIME_BUDGET_S", "780"))
MIN_REMAINING_S = 60          # never start a part with less than this much Lambda time left


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def handler(event, context, session=None, s3=None, table=None, sqs=None):
    s3 = s3 or boto3.client("s3")
    table = table or boto3.resource("dynamodb").Table(os.environ["JOBS_TABLE"])
    sqs = sqs or boto3.client("sqs")
    outcomes = []
    for record in event.get("Records", []):          # batch size 1, but loop to be safe
        job_id = json.loads(record["body"])["job_id"]
        outcomes.append(copy_job(job_id, context, session, s3, table, sqs))
    return outcomes


def copy_job(job_id, context, session, s3, table, sqs) -> str:
    started = time.monotonic()
    bucket, queue_url = os.environ["BUCKET"], os.environ["COPY_QUEUE_URL"]
    conditional_failed = table.meta.client.exceptions.ConditionalCheckFailedException

    job = table.get_item(Key={"job_id": job_id}, ConsistentRead=True).get("Item")
    if job is None:
        log.warning("No job %s; nothing to do", job_id)
        return "missing"
    if job["status"] == "COMPLETE":
        log.info("Job %s already complete (duplicate message)", job_id)
        return "already-complete"

    key, size = job["s3_key"], int(job["size"])
    session = session or drive_session()

    # Start the multipart upload once per job.
    if not job.get("upload_id"):
        meta = {"drive-id": job["drive_id"], "drive-md5": job["md5"],
                "drive-modified": job.get("drive_modified", ""),
                "dataset": job["dataset"], "snapshot": job["snapshot"]}
        upload_id = s3.create_multipart_upload(Bucket=bucket, Key=key, Metadata=meta,
                                               ChecksumAlgorithm="SHA256")["UploadId"]
        try:
            table.update_item(
                Key={"job_id": job_id},
                UpdateExpression="SET upload_id = :u, #s = :copying, updated_at = :t",
                ConditionExpression="attribute_not_exists(upload_id)",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":u": upload_id, ":copying": "COPYING", ":t": _now()})
            job["upload_id"] = upload_id
        except conditional_failed:
            # Another copier started first: drop ours and continue with theirs.
            s3.abort_multipart_upload(Bucket=bucket, Key=key, UploadId=upload_id)
            job = table.get_item(Key={"job_id": job_id}, ConsistentRead=True)["Item"]

    upload_id = job["upload_id"]
    part, offset, lines = int(job["next_part"]), int(job["next_byte"]), int(job.get("lines", 0))
    last_part_s, parts_done = 0.0, 0

    while offset < size:
        remaining_s = context.get_remaining_time_in_millis() / 1000 if context else 900
        out_of_budget = time.monotonic() - started > TIME_BUDGET_S
        too_little_left = remaining_s < max(MIN_REMAINING_S, 2 * last_part_s)
        if parts_done and (out_of_budget or too_little_left):     # always make progress first
            sqs.send_message(QueueUrl=queue_url, MessageBody=json.dumps({"job_id": job_id, "resume": True}))
            log.info("Pausing %s at part %d (%d of %d bytes); continue message sent",
                     job_id, part, offset, size)
            return "paused"

        t0 = time.monotonic()
        end = min(offset + PART_BYTES, size) - 1
        data = read_range(session, job["drive_id"], offset, end)
        if len(data) != end - offset + 1:
            raise IOError(f"Drive returned {len(data)} bytes for range {offset}-{end}")
        s3.upload_part(Bucket=bucket, Key=key, UploadId=upload_id, PartNumber=part,
                       Body=data, ChecksumAlgorithm="SHA256")
        try:
            table.update_item(
                Key={"job_id": job_id},
                UpdateExpression="SET next_part = :np, next_byte = :nb, #l = :l, updated_at = :t",
                ConditionExpression="next_part = :cur",
                ExpressionAttributeNames={"#l": "lines"},
                ExpressionAttributeValues={":np": part + 1, ":nb": end + 1, ":cur": part,
                                           ":l": lines + data.count(b"\n"), ":t": _now()})
        except conditional_failed:
            log.info("Job %s advanced by another copier; stopping this one", job_id)
            return "superseded"
        part, offset, lines = part + 1, end + 1, lines + data.count(b"\n")
        parts_done += 1
        last_part_s = time.monotonic() - t0
        log.info("Job %s: part %d done (%d of %d bytes, %.1fs)", job_id, part - 1, offset, size, last_part_s)

    # All bytes uploaded. S3 holds the part list, so DynamoDB never has to (items max out at 400 KB).
    try:
        parts = []
        for page in s3.get_paginator("list_parts").paginate(Bucket=bucket, Key=key, UploadId=upload_id):
            for p in page.get("Parts", []):
                entry = {"PartNumber": p["PartNumber"], "ETag": p["ETag"]}
                if p.get("ChecksumSHA256"):
                    entry["ChecksumSHA256"] = p["ChecksumSHA256"]
                parts.append(entry)
        s3.complete_multipart_upload(Bucket=bucket, Key=key, UploadId=upload_id,
                                     MultipartUpload={"Parts": sorted(parts, key=lambda p: p["PartNumber"])})
    except ClientError as e:
        # A crash right after completing leaves the job COPYING with the upload gone: check the object.
        if e.response["Error"]["Code"] != "NoSuchUpload":
            raise
        log.info("Upload %s already completed earlier", upload_id)

    landed = s3.head_object(Bucket=bucket, Key=key)
    if landed["ContentLength"] != size or landed["Metadata"].get("drive-md5") != job["md5"]:
        s3.delete_object(Bucket=bucket, Key=key)
        table.update_item(Key={"job_id": job_id}, UpdateExpression="SET #s = :f, updated_at = :t",
                          ExpressionAttributeNames={"#s": "status"},
                          ExpressionAttributeValues={":f": "FAILED", ":t": _now()})
        raise IOError(f"size check failed for {key}: S3 {landed['ContentLength']} vs Drive {size}")

    try:
        table.update_item(Key={"job_id": job_id},
                          UpdateExpression="SET #s = :c, completed_at = :t, updated_at = :t, #r = :r",
                          ConditionExpression="#s <> :c",
                          ExpressionAttributeNames={"#s": "status", "#r": "rows"},
                          ExpressionAttributeValues={":c": "COMPLETE", ":t": _now(), ":r": max(lines - 1, 0)})
    except conditional_failed:
        pass                                          # already marked complete by a duplicate
    s3.put_object(Bucket=bucket, Key=f"manifests/copies/{job['snapshot']}/{job['file_name']}.json",
                  Body=json.dumps({"job_id": job_id, "key": key, "bytes": size,
                                   "rows": max(lines - 1, 0), "completed_at": _now()}).encode())
    log.info("Job %s complete: %s (%d bytes, %d rows)", job_id, key, size, max(lines - 1, 0))
    return "complete"