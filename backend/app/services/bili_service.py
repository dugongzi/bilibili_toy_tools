from app.schemas import VerifyResult


async def verify_triple(bvid: str) -> VerifyResult:
    """三连校验业务入口。

    待实现：
      1. 获取请求方身份 / 凭据
      2. 调用 B 站接口查询该用户对 bvid 的互动状态
      3. 判定并组装 VerifyResult
    """
    raise NotImplementedError("三连校验逻辑待实现")
