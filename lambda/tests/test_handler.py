from handler import parse_s3_key, process_record


class FakeConditionalCheckFailed(Exception):
    pass


class FakeExceptions:
    ConditionalCheckFailedException = FakeConditionalCheckFailed


class FakeMetaClient:
    exceptions = FakeExceptions()


class FakeMeta:
    client = FakeMetaClient()


class FakeS3:
    def head_object(self, Bucket: str, Key: str):
        return {"ContentLength": 20480, "ContentType": "application/pdf"}


class FakeTable:
    def __init__(self, should_fail_condition: bool = False):
        self.meta = FakeMeta()
        self.should_fail_condition = should_fail_condition
        self.updates: list[dict] = []

    def update_item(self, **kwargs):
        if self.should_fail_condition:
            raise FakeConditionalCheckFailed("missing")
        self.updates.append(kwargs)
        return {}


def test_parse_s3_key():
    assert parse_s3_key("uploads/u1/i1/f123/notes+week+1.pdf") == (
        "u1",
        "i1",
        "f123",
        "notes week 1.pdf",
    )
    assert parse_s3_key("uploads/u1/i1/notes+week+1.pdf") == (
        "u1",
        "i1",
        None,
        "notes week 1.pdf",
    )
    assert parse_s3_key("other/u1/i1/file.pdf") is None


def test_process_record_updates_multi_file_entry():
    table = FakeTable()
    record = {
        "s3": {
            "bucket": {"name": "studyboard-notes-bucket"},
            "object": {"key": "uploads/user-1/item-9/file-abc/ders_notu.pdf", "size": 20480},
        }
    }
    res = process_record(record, s3_client=FakeS3(), table=table)
    assert res["status"] == "processed"
    assert res["file_id"] == "file-abc"
    assert res["file_size"] == 20480
    assert res["content_type"] == "application/pdf"
    assert len(table.updates) == 1
    assert table.updates[0]["Key"] == {"user_id": "user-1", "item_id": "item-9"}
    assert table.updates[0]["ExpressionAttributeNames"]["#fid"] == "file-abc"
    assert table.updates[0]["ExpressionAttributeValues"][":entry"]["status"] == "processed"


def test_process_record_missing_item():
    table = FakeTable(should_fail_condition=True)
    record = {
        "s3": {
            "bucket": {"name": "studyboard-notes-bucket"},
            "object": {"key": "uploads/user-1/deleted-item/file-1/ders_notu.pdf", "size": 100},
        }
    }
    res = process_record(record, s3_client=FakeS3(), table=table)
    assert res["status"] == "not_found"
