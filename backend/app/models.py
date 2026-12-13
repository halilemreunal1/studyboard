from typing import Literal
from pydantic import BaseModel, Field

ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "text/plain",
    "text/markdown",
    "image/png",
    "image/jpeg",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class StudyFile(BaseModel):
    file_id: str
    file_key: str
    file_name: str
    content_type: str | None = None
    file_size: int | None = None
    status: Literal["pending", "processed"] = "pending"
    uploaded_at: str | None = None
    processed_at: str | None = None


class StudyItemCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=160)
    course: str = Field(..., min_length=1, max_length=80)
    due_date: str | None = Field(default=None, max_length=32)
    notes: str | None = Field(default="", max_length=2000)


class StudyItemUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    course: str | None = Field(default=None, min_length=1, max_length=80)
    due_date: str | None = Field(default=None, max_length=32)
    notes: str | None = Field(default=None, max_length=2000)


class StudyItemResponse(BaseModel):
    user_id: str
    item_id: str
    title: str
    course: str
    due_date: str | None = None
    notes: str = ""
    status: Literal["pending", "processed"] = "pending"
    files: list[StudyFile] = Field(default_factory=list)
    file_key: str | None = None
    file_name: str | None = None
    file_size: int | None = None
    content_type: str | None = None
    created_at: str
    updated_at: str
    processed_at: str | None = None


class UploadUrlRequest(BaseModel):
    file_name: str = Field(..., min_length=1, max_length=200)
    content_type: str = Field(..., min_length=3, max_length=120)


class UploadUrlResponse(BaseModel):
    file_id: str
    upload_url: str
    file_key: str
    expires_in: int


class DownloadUrlResponse(BaseModel):
    download_url: str
    file_name: str
    expires_in: int
