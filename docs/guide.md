# 测试失败时怎么查

单元测试默认不连接 PostgreSQL、Redis 和云端模型。Embedding 与大模型在测试里被换成固定函数。

| 现象 | 先看哪里 |
| --- | --- |
| `401` | 请求没有带 `Authorization: Bearer <token>`，或 token 无效 |
| `403` 且文案是「需要管理员权限」 | 当前用户是 `agent`。创建、上传、删除、入库只允许 `admin` |
| `409` | 知识库名称重复 |
| `400` 且提到文件 | 空文件、超过大小、或后缀不是 `.txt` / `.md` |
| `502` 且提到未配置 | 没设 `EMBEDDING_*` 或 `LLM_*`。测试里应替换 `app.ai` 里的函数，而不是访问外网 |
| `429` | 同一个用户在窗口内的提问次数超过 `RATE_LIMIT_REQUESTS` |
| `503` 且提到 Redis | 设置了 `REDIS_URL` 但 Redis 没连上。限流失败时会拒绝请求 |
| 回答是「没有覆盖」 | 该知识库没有 `status=ready` 的文档，或文档已被删除 |
| 删除后仍被引用 | 只删了文件、没删 `chunks`，或文档状态仍是 `ready` |

常用命令：

```powershell
cd D:\development\SmartKB\backend
.\.venv\Scripts\python.exe -m pytest tests
```

```powershell
cd D:\development\SmartKB\frontend
npm run build
```

需要真实 PostgreSQL 时再跑 `.\.venv\Scripts\python.exe -m pytest -m integration`。默认的 `pytest tests` 会跳过这 2 个集成用例。
