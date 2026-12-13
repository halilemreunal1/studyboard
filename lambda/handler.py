from datetime import datetime, timezone
import logging
import os
from urllib.parse import unquote_plus

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.config import Config

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_s3_client = None
_dynamodb_table = None


def _get_s3_client():
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client(
            "s3",
            config=Config(
                retries={"total_max_attempts": 3, "mode": "standard"},
                connect_timeout=5,
                read_timeout=10,
            ),
        )
    return _s3_client


def _get_dynamodb_table():
    global _dynamodb_table
    if _dynamodb_table is None:
        table_name = os.environ["DYNAMODB_TABLE_NAME"]
        resource = boto3.resource(
            "dynamodb",
            config=Config(
                retries={"total_max_attempts": 3, "mode": "standard"},
                connect_timeout=5,
                read_timeout=10,
            ),
        )
        _dynamodb_table = resource.Table(table_name)
    return _dynamodb_table


def parse_s3_key(raw_key: str) -> tuple[str, str, str | None, str] | None:
    decoded = unquote_plus(raw_key)
    parts = decoded.split("/", 4)
    if len(parts) == 5 and parts[0] == "uploads" and parts[1] and parts[2] and parts[3]:
        # Multi-file key: uploads/{user_id}/{item_id}/{file_id}/{file_name}
        return parts[1], parts[2], parts[3], parts[4]
    legacy_parts = decoded.split("/", 3)
    if len(legacy_parts) == 4 and legacy_parts[0] == "uploads" and legacy_parts[1] and legacy_parts[2]:
        # Legacy single-file key: uploads/{user_id}/{item_id}/{file_name}
        return legacy_parts[1], legacy_parts[2], None, legacy_parts[3]
    return None


def process_record(record: dict, s3_client=None, table=None) -> dict:
    s3_info = record.get("s3", {})
    bucket = s3_info.get("bucket", {}).get("name")
    raw_key = s3_info.get("object", {}).get("key", "")
    fallback_size = int(s3_info.get("object", {}).get("size", 0))

    parsed = parse_s3_key(raw_key)
    if not bucket or parsed is None:
        logger.warning("Skipping unrecognized S3 key: %s", raw_key)
        return {"status": "skipped", "key": raw_key}

    user_id, item_id, file_id, file_name = parsed
    decoded_key = unquote_plus(raw_key)

    s3 = s3_client or _get_s3_client()
    ddb_table = table or _get_dynamodb_table()

    head = s3.head_object(Bucket=bucket, Key=decoded_key)
    file_size = int(head.get("ContentLength", fallback_size))
    content_type = head.get("ContentType", "application/octet-stream")
    now_iso = datetime.now(timezone.utc).isoformat()

    try:
        if file_id:
            file_entry = {
                "file_id": file_id,
                "file_key": decoded_key,
                "file_name": file_name,
                "file_size": file_size,
                "content_type": content_type,
                "status": "processed",
                "uploaded_at": now_iso,
                "processed_at": now_iso,
            }
            ddb_table.update_item(
                Key={"user_id": user_id, "item_id": item_id},
                UpdateExpression="SET #files.#fid = :entry, #s = :processed, updated_at = :ua",
                ExpressionAttributeNames={"#files": "files", "#fid": file_id, "#s": "status"},
                ExpressionAttributeValues={
                    ":entry": file_entry,
                    ":processed": "processed",
                    ":ua": now_iso,
                },
                ConditionExpression=Attr("user_id").exists() & Attr("files").exists(),
            )
        else:
            ddb_table.update_item(
                Key={"user_id": user_id, "item_id": item_id},
                UpdateExpression=(
                    "SET #s = :processed, file_key = :fk, file_name = :fn, "
                    "file_size = :fs, content_type = :ct, processed_at = :pa, updated_at = :ua"
                ),
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={
                    ":processed": "processed",
                    ":fk": decoded_key,
                    ":fn": file_name,
                    ":fs": file_size,
                    ":ct": content_type,
                    ":pa": now_iso,
                    ":ua": now_iso,
                },
                ConditionExpression=Attr("user_id").exists(),
            )
    except ddb_table.meta.client.exceptions.ConditionalCheckFailedException:
        logger.warning("Study item not found in DynamoDB: user_id=%s item_id=%s", user_id, item_id)
        return {"status": "not_found", "user_id": user_id, "item_id": item_id}

    logger.info(
        "Processed upload user_id=%s item_id=%s file_id=%s size=%d content_type=%s",
        user_id,
        item_id,
        file_id or "legacy",
        file_size,
        content_type,
    )
    return {
        "status": "processed",
        "user_id": user_id,
        "item_id": item_id,
        "file_id": file_id,
        "file_size": file_size,
        "content_type": content_type,
    }


def lambda_handler(event: dict, context) -> dict:
    results = [process_record(record) for record in event.get("Records", [])]
    return {"processed_count": len(results), "results": results}
