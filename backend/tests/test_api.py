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
        if ":pending" in ExpressionAttributeValues:
            item["status"] = ExpressionAttributeValues[":pending"]
            item["file_key"] = ExpressionAttributeValues[":fk"]
            item["file_name"] = ExpressionAttributeValues[":fn"]
            item["content_type"] = ExpressionAttributeValues[":ct"]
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
def client():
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
    return TestClient(app)


def test_health(client: TestClient):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_crud_and_presigned_flow(client: TestClient):
    create_res = client.post(
        "/api/items",
        json={"title": "Cloud Architecture Notes", "course": "COMP401", "due_date": "2026-12-20"},
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["status"] == "pending"
    item_id = created["item_id"]

    list_res = client.get("/api/items")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1

    up_res = client.post(
        f"/api/items/{item_id}/upload-url",
        json={"file_name": "lecture 1.pdf", "content_type": "application/pdf"},
    )
    assert up_res.status_code == 200
    up_body = up_res.json()
    assert up_body["file_key"] == f"uploads/user-123/{item_id}/lecture_1.pdf"
    assert "put_object" in up_body["upload_url"]

    dl_res = client.get(f"/api/items/{item_id}/download-url")
    assert dl_res.status_code == 200
    assert "get_object" in dl_res.json()["download_url"]

    bad_type = client.post(
        f"/api/items/{item_id}/upload-url",
        json={"file_name": "malware.exe", "content_type": "application/x-msdownload"},
    )
    assert bad_type.status_code == 400

    patch_res = client.patch(f"/api/items/{item_id}", json={"title": "Updated Notes"})
    assert patch_res.status_code == 200
    assert patch_res.json()["title"] == "Updated Notes"

    del_res = client.delete(f"/api/items/{item_id}")
    assert del_res.status_code == 204

    after_del = client.get("/api/items")
    assert after_del.json() == []
