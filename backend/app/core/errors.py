"""内核可识别的外部失败类型。

这样 core 不需要 import infra：infra 的 LLMError 继承 ModelUnavailable，
core 只捕获 ModelUnavailable，API 层就能把"模型不可用"和"模型返回格式不对"分开处理。
"""
from __future__ import annotations


class ModelUnavailable(RuntimeError):
    """模型服务不可用：余额不足、限流、鉴权失败、网络不通。

    和"模型返回了不合法 JSON"是两回事——前者应该 503 告诉客户端重试，
    后者才靠重试 + 兜底话术掩盖。
    """
