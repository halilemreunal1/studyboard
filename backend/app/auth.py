from dataclasses import dataclass
from functools import lru_cache
import jwt
from jwt import PyJWKClient
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings

security = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    name: str
    email: str


@lru_cache(maxsize=4)
def _get_jwks_client(tenant_id: str) -> PyJWKClient:
    jwks_url = f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys"
    return PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)


def _allowed_audiences(client_id: str) -> list[str]:
    return [client_id, f"api://{client_id}"]


def verify_entra_token(token: str, settings: Settings) -> AuthenticatedUser:
    if not settings.entra_client_id:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="ENTRA_CLIENT_ID is not configured on the server.",
        )

    jwks_client = _get_jwks_client(settings.entra_tenant_id)
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=_allowed_audiences(settings.entra_client_id),
            options={"require": ["exp", "iss", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired token: {exc}",
        ) from exc

    issuer = claims.get("iss", "")
    tid = claims.get("tid", "")
    expected_issuer = f"https://login.microsoftonline.com/{tid}/v2.0"
    if not tid or issuer != expected_issuer:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token issuer.",
        )

    if settings.entra_tenant_id not in ("common", "organizations", "consumers"):
        if tid != settings.entra_tenant_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token tenant does not match allowed tenant.",
            )

    user_id = claims.get("oid") or claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing user identifier.",
        )

    name = claims.get("name") or claims.get("preferred_username") or "StudyBoard User"
    email = claims.get("preferred_username") or claims.get("email") or claims.get("upn") or ""
    return AuthenticatedUser(user_id=user_id, name=name, email=email)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    if settings.auth_disabled_for_tests:
        return AuthenticatedUser(
            user_id="test-user-001",
            name="Test User",
            email="test@example.com",
        )

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token.",
        )

    return verify_entra_token(credentials.credentials, settings)
