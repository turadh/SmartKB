# 知答（Knowly）

知答（Knowly）是一个 AI 企业知识库和智能客服。管理端负责知识库、文档、用户和系统设置。客服端用检索到的片段回答问题，并给出引用。页面中文显示「知答」，英文显示 Knowly。代码目录、接口和环境变量仍使用 SmartKB。

日常在本机运行三个进程：FastAPI、Celery 工人、Vite。PostgreSQL 和 Redis 用 Docker。没有数据库时，单元测试使用 SQLite，不访问云端模型。

## 1. 目录

```
.env.example                 环境变量模板。复制成 .env，不要提交 .env
docker-compose.yml           本机 PostgreSQL + Redis
docker-compose.prod.yml      生产形态：API、工人、前端、Nginx
deploy/                      Nginx 配置。HTTPS 要另备证书
backend/app/                 FastAPI
backend/run_worker.py        Celery 工人
frontend/src/                React
data/                        上传文件和本地数据，不提交
```

上传文件写在 `data/uploads`。保存名由服务生成，不使用用户给出的路径。

支持的文档：`.txt`、`.md`、`.csv`、`.pdf`、`.docx`、`.xlsx`、`.pptx`。旧版 `.doc`、`.xls`、`.ppt` 不支持。扫描件里的图片文字不会识别。

## 2. 角色

公开注册只能创建客服 `agent`。管理员不会在启动时自动出现，要用下面的脚本创建。密码至少 8 位，并且同时包含字母和数字。

| 操作 | 未登录 | agent | kb_admin | admin |
| --- | --- | --- | --- | --- |
| 查看已授权的知识库并提问 | 401 | 允许 | 允许 | 允许 |
| 进入管理工作台 | 401 | 进入客服页 | 允许 | 允许 |
| 上传、入库、分类和标签 | 401 | 403 | 仅被授权可管理的库 | 允许 |
| 创建或删除知识库、用户和系统设置 | 401 | 403 | 403 | 允许 |

`kb_admin` 由管理员在用户页指定。默认用户可以阅读全部知识库。把用户设成「限制访问」后，只能看到授权记录里的库。

初始化管理员（邮箱和密码来自 `.env`，脚本不会打印密码）：

```powershell
cd D:\development\SmartKB\backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.bootstrap_admin
```

已经有管理员，或这个邮箱已被注册时，脚本会拒绝，不会把现有客服改成管理员。

## 3. 文档怎样变成回答

1. 管理员创建知识库并上传文件。文档状态是 `uploaded`。
2. 点击入库。接口把任务写入数据库并交给 Redis，状态变成 `queued`。
3. Celery 工人取出任务，依次变为 `parsing`、`embedding`，成功后是 `ready`。失败是 `failed`，取消后回到 `uploaded`。
4. 提问时同时做向量检索和关键词检索。引用带真实相似度。PDF 能读出页码时带页码，其他格式不编造页码。
5. 没有可用片段时，直接回答「知识库中没有覆盖这个问题。」，不调用对话模型。
6. 对话页用 SSE 逐段显示回答。停止生成、重新生成、Markdown、点赞和点踩都写在这次对话上。

工人没启动时，文档会停在 `queued`。Redis 连不上、任务送不出去时，文档变为 `failed`，原因是 Celery 未连接。

删除文档或知识库会先进入回收站，并立刻从检索里去掉。文件要等彻底删除或保留天数到期才从磁盘清掉。知识库可以停用：客服列表和检索不再使用它，已有分块还在。

PostgreSQL 的向量列是 pgvector 的 `vector(2048)`。`EMBEDDING_DIMENSIONS` 在 PostgreSQL 上必须是 `2048`。换了不兼容的 Embedding 模型后，新的入库会失败，避免和旧向量混用。地址里包含 `volces.com` 时，向量请求走 `/embeddings/multimodal`。

查询改写、语义缓存、重排、Webhook、邮件和自动备份都在系统设置里，默认关闭。重排地址没填时，问答详情显示「未接入」。

## 4. 启动

先安装 Docker、Python 3.12 或更高版本、Node.js。在仓库根目录：

```powershell
copy .env.example .env
```

编辑 `.env`：`JWT_SECRET` 至少 32 个字符，`ADMIN_PASSWORD` 换成含字母和数字的密码，并填上 `EMBEDDING_API_KEY` 和 `LLM_API_KEY`。`.env` 不要提交。程序从仓库根目录读取它；终端里已经设置的同名变量优先。

```powershell
cd D:\development\SmartKB\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..\frontend
npm install
```

终端 1，数据库和 Redis：

```powershell
cd D:\development\SmartKB
docker compose up -d
```

`docker-compose.yml` 只启动 PostgreSQL 和 Redis，并绑定 `127.0.0.1`。里面的 `smartkb_dev` 只给这台机器上的本地库使用。服务会暴露到局域网或公网时，先改密码。

终端 2，接口：

```powershell
cd D:\development\SmartKB\backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.bootstrap_admin
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

终端 3，入库工人。这个窗口要一直开着：

```powershell
cd D:\development\SmartKB\backend
.\.venv\Scripts\python.exe run_worker.py
```

看到 `celery@... ready` 后，管理工作台的 Celery 才会显示已连接。

终端 4，页面：

```powershell
cd D:\development\SmartKB\frontend
npm run dev
```

打开 http://127.0.0.1:5173 。未登录会进入 `/login`。Vite 把 `/api/...` 去掉前缀后转到 `127.0.0.1:8000`。接口文档在 http://127.0.0.1:8000/docs 。页面右上角可以切换中文和英文。

没有云端密钥时，可以先跑本地替身。它只监听本机：

```powershell
cd D:\development\SmartKB\backend
.\.venv\Scripts\python.exe tests\fake_ai_server.py
```

把两个 `BASE_URL` 都设为 `http://127.0.0.1:8765/v1`，两个 `API_KEY` 设为任意非空字符串，并把 `EMBEDDING_DIMENSIONS` 设为 `4`。这个替身只用于本地演示。单元测试不启动它，而是直接替换调用函数。`EMBEDDING_DIMENSIONS=4` 不能用于已经按 2048 维建好的 PostgreSQL 库。

设置了 `REDIS_URL` 时，每个用户 60 秒最多提问 20 次。超限返回 `429`。Redis 连不上时返回 `503`。没设置 `REDIS_URL` 时，这个限制只在当前进程内计数，入库任务也送不出去。

## 5. 常用接口

| 接口 | 成功 | 常见失败 |
| --- | --- | --- |
| `GET /health` | `200`，`status=ok` | 进程没启动时连不上 |
| `GET /health/ready` | Postgres 和 Redis 都连上时 `200` | 否则 `503`，正文标明哪一个未就绪 |
| `POST /auth/register` | `201`，角色为客服 | 邮箱重复 `409`，密码太弱 `400` |
| `POST /auth/login` | `200` 和 `access_token` | 邮箱或密码错误都是 `401` |
| `GET /auth/me` | `200` | 无 token、token 失效或用户已停用 `401` |
| `POST /knowledge-bases` | `201` | 未登录 `401`，非管理员 `403`，重名 `409` |
| `POST /knowledge-bases/{id}/documents` | `201`，状态 `uploaded` | 后缀不允许、空文件、超限 `400` |
| `POST /documents/{id}/ingest` | `200`，状态 `queued` | Celery 没连上时 `400`，文档变为 `failed` |
| `POST /ask` | `200`，答案和 citations | 未登录 `401`，过频 `429` |
| `POST /conversations/{id}/messages` | `text/event-stream` | 别人的对话 `404` |

工人把 `queued` 做成 `ready` 或 `failed`。测试里设置 `SMARTKB_SYNC_JOBS=1`，入库会在请求里做完并直接返回 `ready`。

## 6. 测试

```powershell
cd D:\development\SmartKB\backend
.\.venv\Scripts\python.exe -m pytest tests
```

默认不连接 PostgreSQL、Redis 和云端模型。带 `integration` 标记、需要真实 PostgreSQL 的用例会被跳过。需要时再跑：

```powershell
.\.venv\Scripts\python.exe -m pytest -m integration
```

前端类型和构建：

```powershell
cd D:\development\SmartKB\frontend
npm run build
```

GitHub Actions 在推送和拉取请求时执行后端的 `pytest`。更多失败对照见 `docs/guide.md`。那份说明里的部分错误范围还停在早期的 txt/md 规则。

## 7. 生产形态编排

日常开发用上面的四个终端。`docker-compose.prod.yml` 会同时启动数据库、Redis、API、Celery 工人、前端和 Nginx，并要求环境变量 `POSTGRES_PASSWORD` 和一份 `.env`。

```powershell
$env:POSTGRES_PASSWORD = "换成数据库密码"
docker compose -f docker-compose.prod.yml config
```

对外端口是 80。HTTPS 配置在 `deploy/nginx.https.conf`。把 `fullchain.pem` 和 `privkey.pem` 放到 `deploy/certs` 之前，不要把编排指到这份配置，否则 Nginx 会因为缺少证书起不来。

`docker-compose.full.yml` 是另一份可选的全栈编排，内存占用更高。16GB 内存的机器日常不要用它。页面端口是 `127.0.0.1:8080`。
