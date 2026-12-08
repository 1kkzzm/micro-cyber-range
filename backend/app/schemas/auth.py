from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=8, max_length=128)


class AccessToken(BaseModel):
    """Access token trả trong body. Refresh token KHÔNG nằm ở đây mà ở cookie HttpOnly
    `cr_refresh` (Path=/api/v1/auth), để JavaScript (và XSS) không đọc được."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int


class WsTicket(BaseModel):
    """Vé dùng 1 lần, sống ~30s, để mở WebSocket (browser không gửi header Authorization)."""

    ticket: str
    expires_in: int
