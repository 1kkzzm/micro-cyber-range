from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str
    password: str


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
