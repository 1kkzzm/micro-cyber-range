from pydantic import BaseModel


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class WsTicket(BaseModel):
    """Vé dùng 1 lần, sống ~30s, để mở WebSocket (browser không gửi header Authorization)."""

    ticket: str
    expires_in: int
