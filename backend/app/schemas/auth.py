from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """Credentials payload for user sign-in."""

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)


class AuthSessionResponse(BaseModel):
    """Cookie-backed authentication confirmation (tokens live in HttpOnly cookies)."""

    authenticated: bool = True
    message: str


class RefreshRequest(BaseModel):
    """Optional payload if refresh_token is passed outside browser cookies."""

    refresh_token: str | None = Field(default=None, min_length=10)


class LogoutRequest(BaseModel):
    """Optional payload if refresh_token is passed outside browser cookies."""

    refresh_token: str | None = Field(default=None, min_length=10)


class ForgotPasswordRequest(BaseModel):
    """Payload for requesting a password reset token."""

    email: str = Field(min_length=3, max_length=255)


class ForgotPasswordResponse(BaseModel):
    """Response after requesting a password reset (includes dev_reset_token locally)."""

    message: str
    dev_reset_token: str | None = None


class ResetPasswordRequest(BaseModel):
    """Payload for resetting a password with a valid reset token."""

    token: str = Field(min_length=10)
    new_password: str = Field(min_length=6, max_length=128)


class MessageResponse(BaseModel):
    """Generic confirmation message."""

    message: str
