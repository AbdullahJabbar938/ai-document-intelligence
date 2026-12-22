from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: int
    email: str
    full_name: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)


class SourceResponse(BaseModel):
    document_id: int
    filename: str
    page_number: int | None
    excerpt: str
    score: float


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceResponse]
    grounded: bool
