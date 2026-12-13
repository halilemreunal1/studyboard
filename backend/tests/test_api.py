import pytest
from fastapi.testclient import TestClient

from app.auth import AuthenticatedUser, get_current_user
from app.aws_clients import get_dynamodb_table, get_s3_client
from app.config import Settings, get_settings
from app.main import create_app


class FakeConditionalCheckFailed(Exception):
    pass


class FakeExceptions:
    ConditionalCheckFailedException = FakeConditionalCheckFailed


class FakeMetaClient:
    exceptions = FakeExceptions()


class FakeMeta:
    client = FakeMetaClient()


class FakeDynamoTable:
    def __init__(self):
        self.meta = FakeMeta()
        self.items: dict[tuple[str, str], dict] = {}

    def put_item(self, Item: dict):
        self.items[(Item["user_id"], Item["item_id"])] = dict(Item)
        return {}

    def get_item(self, Key: dict):
        found = self.items.get((Key["user_id"], Key["item_id"]))
        return {"Item": dict(found)} if found else {}

    def query(self, **kwargs):
        return {"Items": [dict(v) for v in self.items.values()]}

    def update_item(self, Key: dict, ExpressionAttributeNames: dict, ExpressionAttributeValues: dict, UpdateExpression: str, **kwargs):
        k = (Key["user_id"], Key["item_id"])
        if k not in self.items:
            raise FakeConditionalCheckFailed("not found")
        item = self.items[k]
        if ":files" in ExpressionAttributeValues:
            item["files"] = dict(ExpressionAttributeValues[":files"])
            if ":pending" in ExpressionAttributeValues:
                item["status"] = ExpressionAttributeValues[":pending"]
            elif ":s" in ExpressionAttributeValues:
                item["status"] = ExpressionAttributeValues[":s"]
            item["updated_at"] = ExpressionAttributeValues[":u"]
        else:
            for idx_key, attr_name in ExpressionAttributeNames.items():
                val_key = idx_key.replace("#f", ":v")
                item[attr_name] = ExpressionAttributeValues[val_key]
        return {"Attributes": dict(item)}

    def delete_item(self, Key: dict, **kwargs):
        k = (Key["user_id"], Key["item_id"])
        if k not in self.items:
            raise FakeConditionalCheckFailed("not found")
        old = self.items.pop(k)
        return {"Attributes": old}


class FakeS3Client:
    def __init__(self):
        self.deleted: list[tuple[str, str]] = []

    def generate_presigned_url(self, ClientMethod: str, Params: dict, ExpiresIn: int):
        return f"https://s3.eu-north-1.amazonaws.com/{Params['Bucket']}/{Params['Key']}?method={ClientMethod}&exp={ExpiresIn}"

    def delete_object(self, Bucket: str, Key: str):
        self.deleted.append((Bucket, Key))
        return {}


@pytest.fixture
def env():
    fake_table = FakeDynamoTable()
    fake_s3 = FakeS3Client()
    test_settings = Settings(
        aws_region="eu-north-1",
        s3_bucket_name="studyboard-test-bucket",
        dynamodb_table_name="studyboard-items",
        entra_tenant_id="common",
        entra_client_id="test-client-id",
    )

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_dynamodb_table] = lambda: fake_table
    app.dependency_overrides[get_s3_client] = lambda: fake_s3
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id="user-123",
        name="Halil",
        email="halil@example.com",
    )
    return TestClient(app), fake_s3


def test_health(env):
    client, _ = env
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_multi_file_crud_and_cleanup(env):
    client, fake_s3 = env

    create_res = client.post(
        "/api/items",
        json={"title": "Cloud Architecture Notes", "course": "COMP401", "due_date": "2026-12-20"},
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["status"] == "pending"
    assert created["files"] == []
    item_id = created["item_id"]

    # Upload 2 files to the same task
    up1 = client.post(
        f"/api/items/{item_id}/upload-url",
        json={"file_name": "lecture 1.pdf", "content_type": "application/pdf"},
    )
    assert up1.status_code == 200
    f1 = up1.json()
    assert f1["file_key"] == f"uploads/user-123/{item_id}/{f1['file_id']}/lecture_1.pdf"

    up2 = client.post(
        f"/api/items/{item_id}/upload-url",
        json={"file_name": "summary.txt", "content_type": "text/plain"},
    )
    assert up2.status_code == 200
    f2 = up2.json()
    assert f2["file_id"] != f1["file_id"]

    # Both files appear on the task
    items = client.get("/api/items").json()
    assert len(items) == 1
    assert len(items[0]["files"]) == 2

    # Download specific file
    dl_res = client.get(f"/api/items/{item_id}/files/{f1['file_id']}/download-url")
    assert dl_res.status_code == 200
    assert f1["file_key"] in dl_res.json()["download_url"]

    # Unsupported file type rejected
    bad_type = client.post(
        f"/api/items/{item_id}/upload-url",
        json={"file_name": "malware.exe", "content_type": "application/x-msdownload"},
    )
    assert bad_type.status_code == 400

    # Delete first file individually -> deleted from S3 and removed from task
    del_f1 = client.delete(f"/api/items/{item_id}/files/{f1['file_id']}")
    assert del_f1.status_code == 204
    assert ("studyboard-test-bucket", f1["file_key"]) in fake_s3.deleted

    # Upload a 3rd file then delete entire task -> both remaining files deleted from S3
    up3 = client.post(
        f"/api/items/{item_id}/upload-url",
        json={"file_name": "slides.pdf", "content_type": "application/pdf"},
    )
    f3 = up3.json()

    del_task = client.delete(f"/api/items/{item_id}")
    assert del_task.status_code == 204
    deleted_keys = {k for _, k in fake_s3.deleted}
    assert f1["file_key"] in deleted_keys
    assert f2["file_key"] in deleted_keys
    assert f3["file_key"] in deleted_keys
