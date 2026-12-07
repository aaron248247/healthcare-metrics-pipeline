"""Local test of the planner + resumable copier against moto (fake AWS). Run: pip install "moto[s3,dynamodb,sqs]" then python test_chunked.py"""
import json, os, sys, hashlib
os.environ.update(AWS_DEFAULT_REGION="us-east-1", AWS_ACCESS_KEY_ID="x", AWS_SECRET_ACCESS_KEY="x",
                  BUCKET="hc-metrics-lake", DRIVE_FOLDER_ID="F", JOBS_TABLE="drive_sync_jobs",
                  PART_MB="5", TIME_BUDGET_S="0")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boto3
from moto import mock_aws

HEADER = b"CMS Certification Number (CCN),Provider Name\n"
big = HEADER + b"".join(b"%06d,Home %d\n" % (i, i) for i in range(800_000))   # ~13 MB -> 3 parts of 5 MB
bad = b"wrong,columns\n1,2\n"
FILES = {"id1": ("NH_ProviderInfo_Oct2024.csv", big), "id2": ("NH_Penalties_Oct2024.csv", bad)}

class Resp:
    def __init__(s, content): s.content, s.status_code = content, 200
    def raise_for_status(s): pass
    def json(s): return {"files": [{"id": k, "name": n, "md5Checksum": hashlib.md5(b).hexdigest(),
                                    "modifiedTime": "2024-10-01T00:00:00Z", "size": str(len(b))}
                                   for k, (n, b) in FILES.items()]}
class Session:
    calls = 0
    def get(s, url, params=None, headers=None, timeout=None):
        if url.endswith("/files"): return Resp(None)
        fid = url.rsplit("/", 1)[1]; a, b = map(int, headers["Range"][6:].split("-"))
        Session.calls += 1
        return Resp(FILES[fid][1][a:b + 1])
class Ctx:
    def get_remaining_time_in_millis(s): return 600_000

@mock_aws
def run():
    s3 = boto3.client("s3"); s3.create_bucket(Bucket="hc-metrics-lake")
    ddb = boto3.resource("dynamodb")
    table = ddb.create_table(TableName="drive_sync_jobs", KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
                             AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
    sqs = boto3.client("sqs"); q = sqs.create_queue(QueueName="drive-sync-copy")["QueueUrl"]
    os.environ["COPY_QUEUE_URL"] = q
    import lambda_function as lf, copier
    lf.load_contracts = lambda: {"provider_info": ["CMS Certification Number (CCN)", "Provider Name"],
                                 "penalties": ["CMS Certification Number (CCN)", "Penalty Date"]}
    try:
        lf.handler({}, Ctx(), session=Session(), s3=s3, table=table, sqs=sqs)
    except RuntimeError as e:
        print("planner raised as designed:", str(e)[:80])
    jobs = table.scan()["Items"]; print("jobs:", [(j["file_name"], j["status"]) for j in jobs])
    # second planner run: no duplicate job, no new message
    try: lf.handler({}, Ctx(), session=Session(), s3=s3, table=table, sqs=sqs)
    except RuntimeError: pass
    invocations, outcomes = 0, []
    while True:
        msgs = sqs.receive_message(QueueUrl=q, MaxNumberOfMessages=10).get("Messages", [])
        if not msgs: break
        for m in msgs:
            invocations += 1
            outcomes += copier.handler({"Records": [{"body": m["Body"]}]}, Ctx(), session=Session(), s3=s3, table=table, sqs=sqs)
            sqs.delete_message(QueueUrl=q, ReceiptHandle=m["ReceiptHandle"])
    print("copier invocations:", invocations, outcomes)
    job = table.scan()["Items"][0]
    obj = s3.get_object(Bucket="hc-metrics-lake", Key=job["s3_key"])
    body = obj["Body"].read()
    print("status:", job["status"], "rows:", job["rows"], "bytes equal:", body == big, "md5 meta:", obj["Metadata"]["drive-md5"] == hashlib.md5(big).hexdigest())
    # duplicate message after completion
    print("duplicate:", copier.handler({"Records": [{"body": json.dumps({"job_id": job["job_id"]})}]}, Ctx(), session=Session(), s3=s3, table=table, sqs=sqs))
    # third planner run: file now skipped via S3 metadata
    try: lf.handler({}, Ctx(), session=Session(), s3=s3, table=table, sqs=sqs)
    except RuntimeError: pass
    man = sorted(o["Key"] for o in s3.list_objects_v2(Bucket="hc-metrics-lake", Prefix="manifests/run=")["Contents"])
    last = s3.get_object(Bucket="hc-metrics-lake", Key=man[-1])["Body"].read().decode()
    print("last planner run:", [json.loads(l)["status"] for l in last.splitlines()])
    print("quarantine:", [o["Key"] for o in s3.list_objects_v2(Bucket="hc-metrics-lake", Prefix="quarantine/")["Contents"]])
run()