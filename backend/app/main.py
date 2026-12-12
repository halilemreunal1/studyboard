from datetime import datetime, timezone
from decimal import Decimal
import os
import re
import uuid

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError
from fastapi import Depends, FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware

from app.auth import AuthenticatedUser, get_current_user
from app.aws_clients import get_dynamodb_table, get_s3_client
from app.config import Settings, get_settings
from app.models import (
    ALLOWED_CONTENT_TYPES,
    DownloadUrlResponse,
    StudyItemCreate,
    StudyItemResponse,
    StudyItemUpdate,
    UploadUrlRequest,
    UploadUrlResponse,
)

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize_filename(name: str) -> str:
    base = os.path.basename(name).strip()
    cleaned = SAFE_FILENAME_RE.sub("_", base).strip("._")
    return cleaned[:120] or "document.bin"


def _normalize_item(item: dict) -> dict:
    normalized = {}
    for key, value in item.items():
        if isinstance(value, Decimal):
            normalized[key] = int(value) if value % 1 == 0 else float(value)
        else:
            normalized[key] = value
    return normalized


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="1.0.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.get("/health")
    def health(cfg: Settings = Depends(get_settings)) -> dict:
        return {
            "status": "ok",
            "service": cfg.app_name,
            "aws_region": cfg.aws_region,
            "s3_configured": bool(cfg.s3_bucket_name),
            "dynamodb_table": cfg.dynamodb_table_name,
        }

    @app.get("/api/me")
    def get_me(user: AuthenticatedUser = Depends(get_current_user)) -> dict:
        return {
            "user_id": user.user_id,
            "name": user.name,
            "email": user.email,
        }

    @app.get("/api/items", response_model=list[StudyItemResponse])
    def list_items(
        user: AuthenticatedUser = Depends(get_current_user),
        table=Depends(get_dynamodb_table),
    ) -> list[dict]:
        try:
            items: list[dict] = []
            response = table.query(KeyConditionExpression=Key("user_id").eq(user.user_id))
            items.extend(_normalize_item(i) for i in response.get("Items", []))
            while "LastEvaluatedKey" in response:
                response = table.query(
                    KeyConditionExpression=Key("user_id").eq(user.user_id),
                    ExclusiveStartKey=response["LastEvaluatedKey"],
                )
                items.extend(_normalize_item(i) for i in response.get("Items", []))
        except ClientError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to query study items from DynamoDB.",
            ) from exc

        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return items

    @app.post("/api/items", response_model=StudyItemResponse, status_code=status.HTTP_201_CREATED)
    def create_item(
        payload: StudyItemCreate,
        user: AuthenticatedUser = Depends(get_current_user),
        table=Depends(get_dynamodb_table),
    ) -> dict:
        now = _utc_now_iso()
        item = {
            "user_id": user.user_id,
            "item_id": str(uuid.uuid4()),
            "title": payload.title.strip(),
            "course": payload.course.strip(),
            "due_date": payload.due_date.strip() if payload.due_date else None,
            "notes": (payload.notes or "").strip(),
            "status": "pending",
            "created_at": now,
            "updated_at": now,
        }
        try:
            table.put_item(Item=item)
        except ClientError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to save study item to DynamoDB.",
            ) from exc
        return item

    @app.patch("/api/items/{item_id}", response_model=StudyItemResponse)
    def update_item(
        item_id: str,
        payload: StudyItemUpdate,
        user: AuthenticatedUser = Depends(get_current_user),
        table=Depends(get_dynamodb_table),
    ) -> dict:
        updates = {}
        if payload.title is not None:
            updates["title"] = payload.title.strip()
        if payload.course is not None:
            updates["course"] = payload.course.strip()
        if payload.due_date is not None:
            updates["due_date"] = payload.due_date.strip() or None
        if payload.notes is not None:
            updates["notes"] = payload.notes.strip()

        if not updates:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No fields provided for update.",
            )

        updates["updated_at"] = _utc_now_iso()
        expr_names = {}
        expr_values = {}
        clauses = []
        for idx, (field_name, field_value) in enumerate(updates.items()):
            name_key = f"#f{idx}"
            val_key = f":v{idx}"
            expr_names[name_key] = field_name
            expr_values[val_key] = field_value
            clauses.append(f"{name_key} = {val_key}")

        try:
            response = table.update_item(
                Key={"user_id": user.user_id, "item_id": item_id},
                UpdateExpression="SET " + ", ".join(clauses),
                ExpressionAttributeNames=expr_names,
                ExpressionAttributeValues=expr_values,
                ConditionExpression=Attr("user_id").exists(),
                ReturnValues="ALL_NEW",
            )
        except table.meta.client.exceptions.ConditionalCheckFailedException as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Study item not found.",
            ) from exc
        except ClientError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to update study item.",
            ) from exc

        return _normalize_item(response["Attributes"])

    @app.delete("/api/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_item(
        item_id: str,
        user: AuthenticatedUser = Depends(get_current_user),
        table=Depends(get_dynamodb_table),
        s3=Depends(get_s3_client),
        cfg: Settings = Depends(get_settings),
    ) -> Response:
        try:
            response = table.delete_item(
                Key={"user_id": user.user_id, "item_id": item_id},
                ConditionExpression=Attr("user_id").exists(),
                ReturnValues="ALL_OLD",
            )
        except table.meta.client.exceptions.ConditionalCheckFailedException as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Study item not found.",
            ) from exc
        except ClientError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to delete study item.",
            ) from exc

        old_item = response.get("Attributes", {})
        file_key = old_item.get("file_key")
        if file_key and cfg.s3_bucket_name:
            try:
                s3.delete_object(Bucket=cfg.s3_bucket_name, Key=file_key)
            except ClientError:
                pass

        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post("/api/items/{item_id}/upload-url", response_model=UploadUrlResponse)
    def create_upload_url(
        item_id: str,
        payload: UploadUrlRequest,
        user: AuthenticatedUser = Depends(get_current_user),
        table=Depends(get_dynamodb_table),
        s3=Depends(get_s3_client),
        cfg: Settings = Depends(get_settings),
    ) -> UploadUrlResponse:
        if not cfg.s3_bucket_name:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="S3_BUCKET_NAME is not configured.",
            )

        if payload.content_type not in ALLOWED_CONTENT_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported file type. Allowed: PDF, TXT, MD, PNG, JPG, DOCX.",
            )

        safe_name = _sanitize_filename(payload.file_name)
        file_key = f"uploads/{user.user_id}/{item_id}/{safe_name}"

        try:
            table.update_item(
                Key={"user_id": user.user_id, "item_id": item_id},
                UpdateExpression="SET #s = :pending, file_key = :fk, file_name = :fn, content_type = :ct, updated_at = :u",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={
                    ":pending": "pending",
                    ":fk": file_key,
                    ":fn": safe_name,
                    ":ct": payload.content_type,
                    ":u": _utc_now_iso(),
                },
                ConditionExpression=Attr("user_id").exists(),
            )
        except table.meta.client.exceptions.ConditionalCheckFailedException as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Study item not found.",
            ) from exc
        except ClientError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to update item metadata before upload.",
            ) from exc

        upload_url = s3.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": cfg.s3_bucket_name,
                "Key": file_key,
                "ContentType": payload.content_type,
            },
            ExpiresIn=cfg.presigned_url_ttl,
        )
        return UploadUrlResponse(
            upload_url=upload_url,
            file_key=file_key,
            expires_in=cfg.presigned_url_ttl,
        )

    @app.get("/api/items/{item_id}/download-url", response_model=DownloadUrlResponse)
    def create_download_url(
        item_id: str,
        user: AuthenticatedUser = Depends(get_current_user),
        table=Depends(get_dynamodb_table),
        s3=Depends(get_s3_client),
        cfg: Settings = Depends(get_settings),
    ) -> DownloadUrlResponse:
        if not cfg.s3_bucket_name:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="S3_BUCKET_NAME is not configured.",
            )

        try:
            response = table.get_item(Key={"user_id": user.user_id, "item_id": item_id})
        except ClientError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to read study item.",
            ) from exc

        item = response.get("Item")
        if not item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Study item not found.",
            )

        file_key = item.get("file_key")
        if not file_key:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No file uploaded for this study item.",
            )

        file_name = item.get("file_name") or os.path.basename(file_key)
        download_url = s3.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": cfg.s3_bucket_name,
                "Key": file_key,
                "ResponseContentDisposition": f'attachment; filename="{file_name}"',
            },
            ExpiresIn=cfg.presigned_url_ttl,
        )
        return DownloadUrlResponse(
            download_url=download_url,
            file_name=file_name,
            expires_in=cfg.presigned_url_ttl,
        )

    return app


app = create_app()
