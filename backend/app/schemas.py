from pydantic import BaseModel, Field


class VerifyRequest(BaseModel):
    """三连校验入参"""

    bvid: str = Field(..., description="稿件 BV 号")


class VerifyResult(BaseModel):
    """三连校验出参"""

    bvid: str
    liked: bool = False
    coined: bool = False
    favorited: bool = False
    passed: bool = False
