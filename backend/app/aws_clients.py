from functools import lru_cache
import boto3
from botocore.config import Config

from app.config import Settings, get_settings


def _build_client_config() -> Config:
    return Config(
        signature_version="s3v4",
        s3={"addressing_style": "virtual"},
        retries={"total_max_attempts": 3, "mode": "standard"},
        connect_timeout=5,
        read_timeout=10,
    )


@lru_cache(maxsize=1)
def get_s3_client():
    settings: Settings = get_settings()
    endpoint_url = f"https://s3.{settings.aws_region}.amazonaws.com"
    return boto3.client(
        "s3",
        region_name=settings.aws_region,
        endpoint_url=endpoint_url,
        config=_build_client_config(),
    )


@lru_cache(maxsize=1)
def get_dynamodb_table():
    settings: Settings = get_settings()
    resource = boto3.resource(
        "dynamodb",
        region_name=settings.aws_region,
        config=Config(
            retries={"total_max_attempts": 3, "mode": "standard"},
            connect_timeout=5,
            read_timeout=10,
        ),
    )
    return resource.Table(settings.dynamodb_table_name)
