"""外部 API 集成层。

约束：
- 本层不访问业务数据库，不决定物品归属；
- 网络层必须设置超时、有限重试，并在失败时返回明确的降级结果；
- LLM 输出必须经过 :mod:`app.integrations.response_validator` 校验后才能进入业务层。
"""
