from pydantic import BaseModel, Field


class EchoRequest(BaseModel):
    message: str = Field(max_length=100, min_length=3)


class EchoResponse(BaseModel):
    message: str
