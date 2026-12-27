# fastapi-demo

[![License: MITNC-1.1](https://img.shields.io/badge/License-MITNC--1.1-red.svg)](https://github.com/the-shop/mitnc/blob/v1.1/LICENSE)

基于 FastAPI + SQLAlchemy(async) + Pydantic v2 的规范化 Web 项目模板：使用 YAML 管理配置，默认 SQLite，可一行配置切换 PostgreSQL，内置基于 loguru 的控制台 + 文件双写日志，接口文档使用 Scalar（scalar-fastapi）并支持自动导出 OpenAPI 文档，提供时间、JWT（含注销吊销）、加解密、编解码、脱敏等常用工具函数，以及基于 cachebox + JSON 持久化的通用本地缓存组件。

## 项目结构

```text
fastapi-demo/
├── app/
│   ├── main.py                 # 应用入口：create_app、中间件、路由/异常注册
│   ├── api/
│   │   ├── deps.py             # 通用依赖注入（数据库会话、Service 等）
│   │   └── v1/
│   │       ├── router.py       # v1 路由汇总
│   │       └── endpoints/      # 接口层：health.py、auth.py、users.py
│   ├── core/
│   │   ├── config.py           # YAML + 环境变量配置（pydantic-settings）
│   │   ├── logging.py          # 日志封装（loguru）：控制台 + 文件双写、轮转、彩色输出
│   │   ├── openapi.py          # Scalar 文档 UI 注册 + OpenAPI 文档导出（swagger.yml/openapi.json）
│   │   ├── cache.py            # 通用本地缓存（cachebox + JSON 持久化 + 按条目 TTL）
│   │   ├── token_store.py      # JWT 吊销名单（jti 黑名单，基于本地缓存）
│   │   ├── clock.py            # now_ms()：UTC 毫秒时间戳（13 位）
│   │   ├── exceptions.py       # 业务异常与统一异常处理（含 401 令牌相关异常）
│   │   └── security.py         # 应用级安全：密码哈希、JWT 签发/校验/吊销、对称加解密
│   ├── db/
│   │   ├── base.py             # ORM 基类
│   │   ├── mixins.py           # TimestampMixin（毫秒时间戳）+ SoftDeleteMixin（软删除）
│   │   ├── session.py          # 按驱动创建异步引擎 + 会话依赖 get_db
│   │   └── init_db.py          # 开发环境建表
│   ├── models/                 # SQLAlchemy ORM 模型
│   ├── schemas/                # Pydantic 请求/响应模型
│   ├── repositories/           # 数据访问层（只做 CRUD）
│   ├── services/               # 业务逻辑层（校验、编排）
│   └── utils/                  # 通用工具函数（纯函数、无全局状态）
│       ├── time.py             # 毫秒时间戳格式化/解析/当天起止
│       ├── encoding.py         # Base64 / URL-safe Base64、哈希摘要、HMAC-SHA256
│       ├── crypto.py           # AES-256-GCM 对称加解密、密钥生成
│       ├── jwt.py              # JWT 编解码低层工具（PyJWT）
│       └── mask.py             # 脱敏：通用字符串、邮箱、手机号
├── config/
│   ├── config.yaml             # 基础配置（默认 sqlite），所有环境共享
│   ├── config.dev.yaml         # 开发环境覆盖（APP_ENV=dev，默认）
│   ├── config.prod.yaml        # 生产环境示例（APP_ENV=prod，使用 postgres）
│   └── config.local.yaml.example  # 本地私有配置示例（复制为 config.local.yaml）
├── tests/                      # pytest + httpx 异步测试
├── pyproject.toml              # 依赖与工具配置（uv / ruff / pytest）
├── uv.lock
├── LICENSE                     # MIT + No Capture License（MITNC-1.1）
└── README.md
```

分层约定：`endpoints -> services -> repositories -> models`。接口层只做参数解析与响应组装，业务规则放在 Service，SQL 放在 Repository。

## 快速开始

```bash
# 安装依赖（含开发依赖）
uv sync

# 启动开发服务器
uv run uvicorn app.main:app --reload
```

- Scalar 接口文档: http://127.0.0.1:8000/scalar （由 `scalar-fastapi` 提供，已替换内置的 `/docs` 与 `/redoc`）
- OpenAPI JSON: http://127.0.0.1:8000/openapi.json
- 健康检查: http://127.0.0.1:8000/api/v1/health
- 启动应用时会按配置自动生成 `swagger.yml`（位于项目根目录，已在 `.gitignore` 中忽略）

## 常用命令

```bash
uv run pytest          # 运行测试
uv run ruff check .    # 代码检查
uv run ruff format .   # 代码格式化
uv sync --upgrade      # 升级所有依赖到最新版本
```

## 配置管理（YAML）

配置加载顺序（优先级从高到低，先命中的来源生效）：

1. 显式传参 `Settings(...)`
2. 进程环境变量：前缀 `APP_`，嵌套字段用 `__` 分隔，**默认覆盖 YAML 中的同名配置**
3. 项目根目录的 `.env` 文件（可选，格式同环境变量，如 `APP_DEBUG=false`）
4. `APP_CONFIG_FILE` 指定的 YAML 文件（可选，深度合并覆盖）
5. `config/config.<APP_ENV>.yaml` 环境配置文件（默认 `APP_ENV=dev`）
6. `config/config.yaml` 基础配置（必须存在）
7. 代码中的默认值

> 环境变量只覆盖它指定的字段，其余字段仍来自 YAML。例如只设置 `APP_DATABASE__POSTGRES__HOST=db.internal` 时，端口、库名等仍取 YAML 里的值；列表类型需写成 JSON，如 `APP_CORS_ORIGINS='["https://a.com"]'`。

- `config/config.yaml`：公共默认值，默认 `database.driver: sqlite`。
- `config/config.dev.yaml`：开发环境覆盖（默认开启 `debug`）。
- `config/config.prod.yaml`：生产环境示例，切换为 PostgreSQL。
- 本地私有配置：复制 `config/config.local.yaml.example` 为 `config/config.local.yaml`（已被 git 忽略），用 `APP_ENV=local` 启用。

### 数据库配置

`database.driver` 支持 `sqlite` 与 `postgres`：

```yaml
# SQLite（默认）
database:
  driver: sqlite
  sqlite:
    path: data/fastapi-demo.db   # 相对项目根目录；":memory:" 为内存库

# PostgreSQL
database:
  driver: postgres
  postgres:
    host: localhost
    port: 5432
    user: postgres
    password: postgres
    name: fastapi_demo
    ssl: false
  pool_size: 5
  max_overflow: 10
  pool_timeout: 30
  pool_recycle: 1800
```

对应连接串会自动拼装：`sqlite+aiosqlite:///...` 或 `postgresql+asyncpg://...`（SQLite 驱动 `aiosqlite`、PostgreSQL 驱动 `asyncpg` 均已安装）。

切换方式任选其一：

```bash
# 1. 使用环境配置文件（config.prod.yaml 中 driver: postgres）
APP_ENV=prod uv run uvicorn app.main:app

# 2. 只改驱动和连接参数
APP_DATABASE__DRIVER=postgres APP_DATABASE__POSTGRES__HOST=db.internal uv run uvicorn app.main:app
```

Windows PowerShell 设置环境变量：`$env:APP_ENV = "prod"`。

### 环境变量覆盖示例

| 环境变量 | 说明 |
| --- | --- |
| `APP_ENV` | 选择 `config/config.<env>.yaml`，默认 `dev` |
| `APP_CONFIG_FILE` | 追加加载自定义 YAML 文件（相对项目根目录或绝对路径） |
| `APP_DEBUG` | 覆盖 `debug` |
| `APP_DATABASE__DRIVER` | 覆盖数据库驱动：`sqlite` / `postgres` |
| `APP_DATABASE__SQLITE__PATH` | 覆盖 SQLite 文件路径 |
| `APP_DATABASE__POSTGRES__HOST` | 覆盖 PostgreSQL 主机 |
| `APP_DATABASE__POSTGRES__PORT` | 覆盖 PostgreSQL 端口 |
| `APP_DATABASE__POSTGRES__USER` | 覆盖 PostgreSQL 用户 |
| `APP_DATABASE__POSTGRES__PASSWORD` | 覆盖 PostgreSQL 密码（推荐生产环境用此方式注入密钥） |
| `APP_DATABASE__POSTGRES__NAME` | 覆盖 PostgreSQL 数据库名 |
| `APP_DATABASE__ECHO` | 是否打印 SQL |
| `APP_CORS_ORIGINS` | JSON 数组，如 `["https://a.com"]` |
| `APP_LOGGING__LEVEL` | 日志级别 |
| `APP_LOGGING__CONSOLE__ENABLED` | 是否输出到控制台 |
| `APP_LOGGING__FILE__ENABLED` | 是否输出到文件 |
| `APP_LOGGING__FILE__PATH` | 日志文件路径（相对项目根目录或绝对路径） |
| `APP_LOGGING__FILE__MAX_BYTES` | 单文件轮转大小（字节） |
| `APP_OPENAPI__UI__ENABLED` | 是否开启 Scalar 在线接口文档 UI |
| `APP_OPENAPI__UI__PATH` | Scalar 文档访问路径，默认 `/scalar` |
| `APP_OPENAPI__UI__THEME` | Scalar 主题，如 `default`、`moon`、`purple`、`kepler` |
| `APP_OPENAPI__UI__DARK_MODE` | 是否默认暗色模式 |
| `APP_OPENAPI__EXPORT__ENABLED` | 是否在应用创建时自动导出 OpenAPI 文档 |
| `APP_OPENAPI__EXPORT__PATH` | 导出文件路径，按后缀 `.json` 输出 JSON，其余输出 YAML |
| `APP_SECURITY__JWT__SECRET_KEY` | JWT 签名密钥（生产环境必须通过环境变量注入） |
| `APP_SECURITY__JWT__ALGORITHM` | JWT 算法：`HS256` / `HS384` / `HS512` |
| `APP_SECURITY__JWT__ACCESS_TOKEN_EXPIRE_MINUTES` | 访问令牌有效期（分钟），默认 30 |
| `APP_SECURITY__JWT__REFRESH_TOKEN_EXPIRE_DAYS` | 刷新令牌有效期（天），默认 7 |
| `APP_SECURITY__JWT__ISSUER` | JWT 签发者 `iss`，默认 `fastapi-demo` |
| `APP_SECURITY__CRYPTO__SECRET_KEY` | AES-256-GCM 对称加密密钥（生产环境必须通过环境变量注入） |
| `APP_CACHE__PERSIST` | 本地缓存是否持久化到 JSON 文件，默认 `true` |
| `APP_CACHE__PATH` | 缓存 JSON 文件路径，默认 `data/cache.json` |
| `APP_CACHE__MAXSIZE` | 缓存最大条目数，默认 `10000` |
| `APP_CACHE__DEFAULT_TTL` | 缓存默认过期秒数，不设置表示不过期 |
| `APP_CACHE__AUTO_PERSIST` | 是否每次写操作立即落盘，默认 `true` |

> 密码请勿写入仓库：生产环境通过 `APP_DATABASE__POSTGRES__PASSWORD` 注入，日志中通过 `database.safe_url` 输出脱敏连接串。

## 日志（loguru）

`app/core/logging.py` 基于 [loguru](https://github.com/Delgan/loguru) 封装日志系统，`create_app()` 中调用 `setup_logging()` 完成初始化，支持控制台 + 文件双写：

- 控制台：输出到 stdout，在终端中按级别着色（`colored: true`），重定向到文件或管道时自动关闭颜色；支持 `NO_COLOR` 环境变量禁用颜色。
- 文件：输出到 `logs/app.log`（UTF-8），超过 `max_bytes` 后由 loguru 轮转为 `app.<时间戳>.log`，最多保留 `backup_count` 个历史文件（loguru retention）；设置 `max_bytes: 0` 可关闭轮转。
- 接管 uvicorn 与标准库 logging：通过 `InterceptHandler` 转发到 loguru，`uvicorn`、`uvicorn.error`、`uvicorn.access` 以及 SQLAlchemy 等第三方库的日志同样双写，并保留原日志器名称。
- 幂等：每次调用 `setup_logging()` 会先移除全部旧 sink 再重新添加，不会重复输出。
- 支持按日志器名称单独覆盖级别，避免 `DEBUG` 模式下第三方库刷屏。

配置位于 `config/config.yaml`（`config.dev.yaml` 将级别覆盖为 `DEBUG`）：

```yaml
logging:
  level: INFO                 # DEBUG | INFO | WARNING | ERROR | CRITICAL
  loggers:                    # 按日志器名称覆盖级别，最长前缀优先
    asyncio: WARNING
    aiosqlite: WARNING
    sqlalchemy.engine: WARNING
  # loguru 格式模板，支持 <green> 等颜色标签（colorize=false 时标签会被自动移除）
  format: "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level:<8}</level> | <cyan>{name}</cyan> | <level>{message}</level>"
  console:
    enabled: true
    colored: true
  file:
    enabled: true
    path: logs/app.log        # 相对路径基于项目根目录
    max_bytes: 10485760       # 10MB，0 表示不轮转
    backup_count: 5           # 保留的历史日志文件数量
    encoding: utf-8
```

业务代码中这样使用（loguru 使用 `{}` 占位符，而不是 `%s`）：

```python
from app.core.logging import get_logger

logger = get_logger(__name__)
logger.info("user {} created", user.id)

# 也可以直接使用 loguru 原生 logger（{name} 自动取当前模块名）
from loguru import logger as loguru_logger

loguru_logger.info("order {} paid", order_id)
```

也可以只关闭其中一路输出：`APP_LOGGING__CONSOLE__ENABLED=false`（仅写文件）或 `APP_LOGGING__FILE__ENABLED=false`（仅写控制台）。

## 接口文档（Scalar + OpenAPI 导出）

接口文档 UI 基于 [scalar-fastapi](https://github.com/scalar/scalar/tree/main/integrations/fastapi)，在 `app/core/openapi.py` 中封装，`create_app()` 时按配置注册。FastAPI 内置的 Swagger UI（`/docs`）与 ReDoc（`/redoc`）默认关闭，统一由 Scalar 提供。

配置位于 `config/config.yaml`（`config.prod.yaml` 中默认关闭 UI 与导出）：

```yaml
openapi:
  ui:
    enabled: true             # 是否开启在线文档 UI（可通过 APP_OPENAPI__UI__ENABLED 覆盖）
    path: /scalar             # 访问路径，默认 /scalar
    title: FastAPI Demo       # 浏览器标签页标题，留空使用 app_name
    theme: default            # default | moon | purple | kepler | saturn | mars | ...
    layout: modern            # modern | classic
    dark_mode: false
    show_sidebar: true
    default_open_all_tags: false
  export:
    enabled: true             # 应用创建时自动导出 OpenAPI 文档
    path: swagger.yml         # 相对项目根目录；可改为 openapi.yaml、openapi.json
```

- **开启/关闭 UI**：把 `openapi.ui.enabled` 改为 `false`（或设置 `APP_OPENAPI__UI__ENABLED=false`），`/scalar` 将返回 404；`/openapi.json` 仍保留，供外部工具使用。
- **自动导出**：默认在每次创建应用（包括 `uvicorn` 启动与 `--reload`）时把当前 OpenAPI schema 写入 `swagger.yml`（YAML）。文件后缀为 `.json` 时输出 JSON，例如 `openapi.json`；`.yaml` / `.yml` 输出 YAML。导出过程无需启动 HTTP 服务，写入日志会提示导出路径。
- **使用方法**：生成的 `swagger.yml` 可直接导入 Apifox、Postman、Swagger Editor 或用于前端代码生成。
- **关闭导出**：`openapi.export.enabled: false`（或 `APP_OPENAPI__EXPORT__ENABLED=false`）。
- 自定义配置入口：`app.core.config.openapi`（`ui`、`export`）。

示例：

```bash
# 关闭在线文档 UI
APP_OPENAPI__UI__ENABLED=false uv run uvicorn app.main:app

# 改为导出 openapi.json
APP_OPENAPI__EXPORT__PATH=openapi.json uv run uvicorn app.main:app
```

## 接口一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/health` | 健康检查 |
| POST | `/api/v1/auth/register` | 用户注册（邮箱 + 用户名 + 密码） |
| POST | `/api/v1/auth/login` | 用户登录（用户名或邮箱 + 密码），返回访问令牌与刷新令牌 |
| POST | `/api/v1/auth/refresh` | 用刷新令牌换取新令牌对（旧刷新令牌立即失效） |
| GET | `/api/v1/auth/me` | 当前登录用户信息（需 Bearer 令牌） |
| GET | `/api/v1/auth/session` | 当前访问令牌信息（需 Bearer 令牌，受保护接口示例） |
| POST | `/api/v1/auth/logout` | 退出登录，吊销当前访问令牌（可选同时吊销刷新令牌） |
| POST | `/api/v1/users` | 创建用户 |
| GET | `/api/v1/users?offset=0&limit=20` | 用户列表 |
| GET | `/api/v1/users/{user_id}` | 用户详情 |
| PATCH | `/api/v1/users/{user_id}` | 更新用户 |
| DELETE | `/api/v1/users/{user_id}` | 删除用户 |

## 时间字段约定（毫秒时间戳）

项目内所有时间字段统一使用 **UTC 毫秒时间戳（13 位整数）**，不使用 `DATETIME` / 字符串：

- 数据库：列为 `BIGINT`，由 `app/db/mixins.py` 的 `TimestampMixin` 提供 `created_at`、`updated_at`；新模型直接继承即可：
  ```python
  from app.db.base import Base
  from app.db.mixins import TimestampMixin


  class Order(TimestampMixin, Base):
      __tablename__ = "orders"
      ...
  ```
  `created_at` 在插入时由 `now_ms()` 生成，`updated_at` 在插入与每次 UPDATE 时自动刷新（Python 侧生成，SQLite 与 PostgreSQL 行为一致，无时区差异）。
- 接口：`created_at`、`updated_at` 同样返回 13 位毫秒整数，例如：
  ```json
  {
    "id": 1,
    "email": "alice@example.com",
    "username": "alice",
    "is_active": true,
    "created_at": 1766822407123,
    "updated_at": 1766822407123
  }
  ```
- 生成当前时间：`from app.core.clock import now_ms`。
- 排序、范围查询直接按整数比较即可；前端 `new Date(timestamp)` 可直接解析为毫秒时间。

> 注意：`users` 表的时间列类型已从 `DATETIME` 改为 `BIGINT`，开发环境如果保留着旧版 `data/fastapi-demo.db`，请删除后重新启动（或使用 Alembic 迁移）。

## 软删除（SoftDeleteMixin）

`app/db/mixins.py` 的 `SoftDeleteMixin` 为模型提供软删除能力，`User` 已接入：

- `deleted_at`：`BIGINT NOT NULL`，默认 `-1` 表示未删除；删除后写入该次删除的 UTC 毫秒时间戳（13 位整数）。
- `is_deleted`：属性，`deleted_at != -1` 时为 `True`。
- `soft_delete()`：标记删除；已删除时重复调用不会覆盖首次删除时间。
- `restore()`：恢复为未删除（`deleted_at` 重置为 `-1`）。
- `not_deleted()`：类方法，返回查询条件 `Model.deleted_at == -1`。

```python
from app.db.base import Base
from app.db.mixins import SoftDeleteMixin, TimestampMixin


class Order(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "orders"
    ...
```

使用约定：

- 查询时需要自行加上 `Model.not_deleted()` 过滤条件，否则会查出已软删除的记录。示例仓库 `UserRepository` 的 `get`、`list`、`get_by_email`、`get_by_username` 默认都会过滤，`include_deleted=True` 时才包含已删除记录。
- `UserRepository.delete()` 现在执行软删除（更新 `deleted_at`），不再物理删除；被删除用户调用详情/更新/删除接口都会返回 404，列表中也不再出现。
- 被软删除的用户记录仍占用 `email` / `username` 唯一索引，重新注册相同邮箱或用户名会返回 409（业务层已做校验，不会抛数据库异常）。如果后续希望删除后可以复用邮箱，需要调整唯一约束策略（如改为部分唯一索引或删除时改写唯一字段）。
- 恢复示例（在 Service / 脚本中）：`user = await repo.get_by_email(email, include_deleted=True); user.restore(); await session.commit()`。
- 如需物理删除，可对已软删除记录直接执行 `await session.delete(user)`。

## 工具函数（app/utils）

`app/utils/` 下是按领域拆分的纯函数工具包，可直接 `from app.utils import xxx` 或从子模块导入。

### 时间（`app/utils/time.py`）

项目统一使用 UTC 毫秒时间戳（13 位整数），格式化/解析默认本地时区，可传 IANA 时区名或 `tzinfo`：

```python
from app.utils import (
    datetime_to_ms,
    end_of_day_ms,
    format_iso,
    format_ms,
    ms_to_datetime,
    now_ms,
    parse_ms,
    start_of_day_ms,
)

ms = now_ms()  # 当前毫秒时间戳
format_ms(ms)  # '2026-12-27 15:20:00'（本地时区）
format_ms(ms, tz="Asia/Shanghai")  # 指定时区
format_ms(ms, "%Y/%m/%d %H:%M", tz="UTC")  # 自定义格式
format_iso(ms, tz="UTC")  # '2026-12-27T07:20:00.123+00:00'
parse_ms("2026-12-27 15:20:00", tz="Asia/Shanghai")  # 字符串 -> 毫秒时间戳
start_of_day_ms(ms, tz="Asia/Shanghai")  # 当天 00:00:00.000
end_of_day_ms(ms, tz="Asia/Shanghai")  # 当天 23:59:59.999
ms_to_datetime(ms, tz="UTC")  # 带时区的 datetime
datetime_to_ms(dt)  # datetime -> 毫秒（精确到毫秒）
```

### 编解码与摘要（`app/utils/encoding.py`）

```python
from app.utils import base64_decode, base64_decode_text, base64_encode, hash_digest, hmac_sha256

base64_encode("hello")  # 'aGVsbG8='
base64_encode("hello", urlsafe=True)  # URL-safe 字符集 -_
base64_decode("aGVsbG8=")  # b'hello'（自动补全 = 填充）
base64_decode_text("aGVsbG8=")  # 'hello'
hash_digest("hello", "sha256")  # 十六进制摘要，支持 md5/sha1/sha256/sha512 等
hmac_sha256("secret", "payload")  # HMAC-SHA256 十六进制签名（回调验签）
```

### 对称加解密（`app/utils/crypto.py` + `app/core/security.py`）

基于 `cryptography` 的 AES-256-GCM 认证加密：密钥经 SHA-256 派生，每次加密使用随机 nonce，密文为 URL-safe Base64 字符串，被篡改或密钥错误会抛出 `DecryptionError`。

```python
# 纯函数版：显式传密钥（适合脚本 / 单元测试）
from app.utils import DecryptionError, encrypt_text, decrypt_text, generate_secret_key

token = encrypt_text("13800138000", "my-secret")  # 同一明文每次密文不同
decrypt_text(token, "my-secret")  # '13800138000'
generate_secret_key()  # 生成随机密钥

# 应用版：使用 config.yaml 中 security.crypto.secret_key（或用环境变量注入）
from app.core.security import encrypt_text as encrypt, decrypt_text as decrypt

token = encrypt("敏感数据")
decrypt(token)
```

### JWT（`app/utils/jwt.py` + `app/core/security.py`）

底层工具基于 PyJWT，应用级封装读取 `config.yaml` 的 `security.jwt` 配置，区分 `access` 与 `refresh` 令牌：

```python
from app.core.security import (
    TOKEN_TYPE_ACCESS,
    TOKEN_TYPE_REFRESH,
    create_access_token,
    create_refresh_token,
    decode_token,
    revoke_token,
)
from app.core.exceptions import TokenExpiredError, TokenInvalidError, TokenRevokedError

access = create_access_token(user.id, {"role": "admin"})  # 默认 30 分钟
refresh = create_refresh_token(user.id)  # 默认 7 天

try:
    payload = decode_token(access, expected_type=TOKEN_TYPE_ACCESS)
    # payload: {"sub": "1", "type": "access", "jti": "...", "iat": ..., "exp": ..., "iss": "fastapi-demo", "role": "admin"}
except TokenExpiredError:  # HTTP 401, code="token_expired"
    ...
except TokenInvalidError:  # HTTP 401, code="invalid_token"（签名错误、类型不符、缺少 jti 等）
    ...
except TokenRevokedError:  # HTTP 401, code="token_revoked"（已注销）
    ...

revoke_token(access)  # 注销：把 jti 写入吊销名单，TTL = 令牌剩余有效期
```

- 标准声明：`sub`（用户标识，字符串）、`iat` / `exp`（按 RFC 7519 使用**秒**精度以便与各语言 JWT 库互通）、`iss`、`jti`（32 位随机十六进制唯一 ID）、`type`（`access` / `refresh`），业务自定义声明放在 `extra_claims`。
- `extra_claims` 不能覆盖 `sub` / `exp` / `iat` / `iss` / `aud` / `jti` / `type` 等系统声明。
- `decode_token(..., expected_type="refresh")` 可限制令牌用途，防止刷新令牌被当作访问令牌使用。
- `decode_token` 默认要求令牌必须带 `jti`，并检查吊销名单；内部流程可传 `check_revoked=False` 跳过吊销检查。
- 异常 `TokenExpiredError` / `TokenInvalidError` / `TokenRevokedError` 继承自 `AppError`（HTTP 401），会由统一异常处理器输出 `{"code": "token_expired" | "invalid_token" | "token_revoked", "message": "..."}`。
- 低层工具 `app.utils.jwt.encode_jwt` / `decode_jwt` 需显式传入密钥与 `algorithms`，不依赖配置，也不检查吊销名单。

#### 注销与吊销（jti 黑名单）

JWT 本身无状态，为了在有效期内作废已签发的令牌，项目用 `app/core/token_store.py` 维护一份基于本地缓存的 **jti 黑名单**：

- 签发时每个令牌都有唯一的 `jti`（UUID4 十六进制）。
- 调用 `revoke_token(token)` 或 `POST /api/v1/auth/logout` 时，把 `jti` 写入缓存，TTL 设为 `exp - 当前时间`；令牌自然过期后黑名单条目自动清除，不会无限增长。
- `decode_token` 校验签名/有效期/类型后查询黑名单，命中则抛出 `TokenRevokedError`（HTTP 401，`code="token_revoked"`）。
- 缓存开启 `cache.persist` 时，黑名单随缓存写入 `data/cache.json`，**应用重启后吊销记录仍然有效**；重启时自动跳过已过期的条目。
- 仅支持单进程本地缓存；多实例部署时请把 `app/core/token_store.py` 中的缓存调用替换为 Redis 等同 key 实现。
- `revoke_token` 只吊销传入的那一个令牌；如需吊销刷新令牌，同样调用 `revoke_token(refresh, expected_type=TOKEN_TYPE_REFRESH)`，或使用注销接口的可选 `refresh_token` 参数（仅允许注销与访问令牌同一 `sub` 的刷新令牌）。

鉴权接口（`app/api/v1/endpoints/auth.py` + `app/services/auth.py`）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/auth/register` | 注册：请求体 `{"email", "username", "password"}`，返回 201 与用户信息（不返回密码）；邮箱/用户名重复返回 409 `conflict`，含已软删除记录 |
| POST | `/api/v1/auth/login` | 登录：请求体 `{"account", "password"}`，`account` 可填用户名或邮箱，返回 `TokenPair`；账号不存在或密码错误统一返回 401 `invalid_credentials`，账号被停用返回 403 `forbidden` |
| POST | `/api/v1/auth/refresh` | 用 `{"refresh_token": "..."}` 换取新的令牌对；旧刷新令牌立即吊销（令牌轮换）；无效/过期/已吊销返回 401 |
| GET | `/api/v1/auth/me` | 返回当前登录用户信息（`UserRead`）：需要 `Authorization: Bearer <access_token>`；令牌无效/过期/已吊销或用户不存在/已软删除返回 401，用户被停用返回 403 |
| GET | `/api/v1/auth/session` | 返回当前访问令牌的 `sub`、`jti`、`iat`、`exp` 与业务声明；无效/过期/已吊销返回 401 |
| POST | `/api/v1/auth/logout` | 需要 `Authorization: Bearer <access_token>`，返回 204 并吊销该访问令牌；可选请求体 `{"refresh_token": "..."}` 同时吊销刷新令牌；重复调用幂等 |

登录/刷新成功返回的 `TokenPair`：

```json
{
  "access_token": "<jwt>",
  "refresh_token": "<jwt>",
  "token_type": "bearer",
  "expires_in": 1800,
  "refresh_expires_in": 604800
}
```

- 访问令牌的 `sub` 为用户 ID 字符串，并附带 `username` 业务声明；把 `access_token` 放入请求头 `Authorization: Bearer <token>` 即可访问受保护接口（在 Scalar 文档中点击 Authorize 填入）。
- 刷新令牌只能用于 `/auth/refresh`，访问令牌不能用于刷新；每次刷新都会轮换刷新令牌，旧刷新令牌进入吊销名单，客户端需保存新返回的令牌对。
- `GET /api/v1/auth/me` 通过依赖 `CurrentUser`（`app/api/deps.py`）解析用户，新接口可直接声明 `user: CurrentUser` 获取当前登录用户。

完整流程示例：

```bash
# 1. 注册（成功返回 201）
curl -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"alice@example.com","username":"alice","password":"s3cret-password"}'

# 2. 登录（account 可填用户名或邮箱），拿到 access_token 与 refresh_token
curl -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"account":"alice","password":"s3cret-password"}'

# 3. 查看当前登录用户
curl -H "Authorization: Bearer <access_token>" http://127.0.0.1:8000/api/v1/auth/me

# 4. 刷新令牌（旧 refresh_token 失效，保存返回的新令牌对）
curl -X POST http://127.0.0.1:8000/api/v1/auth/refresh \
  -H "Content-Type: application/json" \
  -d '{"refresh_token":"<refresh_token>"}'

# 5. 注销：吊销访问令牌与刷新令牌；之后再用同一令牌访问返回 401 token_revoked
curl -X POST http://127.0.0.1:8000/api/v1/auth/logout \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"refresh_token":"<refresh_token>"}'
```

也可以直接签发一个访问令牌用于调试（如在 Python 中）：

```bash
# 生成访问令牌（示例）
uv run python -c "from app.core.security import create_access_token; print(create_access_token(1, {'role': 'admin'}))"

# 查看令牌信息
curl -H "Authorization: Bearer <token>" http://127.0.0.1:8000/api/v1/auth/session
```

- JWT 密钥配置在 `security.jwt.secret_key`，默认值仅用于本地开发，**生产环境必须通过 `APP_SECURITY__JWT__SECRET_KEY` 注入**（HS256 建议 ≥ 32 字节，HS512 建议 ≥ 64 字节）。

```yaml
security:
  jwt:
    secret_key: change-me-in-production-0123456789abcdef0123456789abcdef
    algorithm: HS256
    access_token_expire_minutes: 30
    refresh_token_expire_days: 7
    issuer: fastapi-demo
  crypto:
    secret_key: change-me-in-production-0123456789abcdef0123456789abcdef
```

### 脱敏（`app/utils/mask.py`）

```python
from app.utils import mask, mask_email, mask_phone

mask("13800138000", keep_start=3, keep_end=4)  # '138****8000'
mask_email("alice@example.com")  # 'a****@example.com'
mask_phone("13800138000")  # '138****8000'
```

## 本地缓存（cachebox + JSON 持久化）

`app/core/cache.py` 基于 [cachebox](https://github.com/awolverp/cachebox) 的 `VTTLCache` 封装了通用本地缓存 `LocalCache`，可供任意业务使用（JWT 吊销名单就是用它的一个业务方）。支持按条目设置 TTL、最大条目数淘汰、JSON 文件持久化与原子写入。

配置位于 `config/config.yaml`（环境变量可用 `APP_CACHE__*` 覆盖）：

```yaml
cache:
  persist: true          # 是否持久化到本地 JSON 文件；false 时仅进程内内存缓存
  path: data/cache.json  # 相对项目根目录；整个 data/ 已被 .gitignore 忽略
  maxsize: 10000         # 最大条目数，超出后淘汰最早插入的条目
  default_ttl: null      # 默认过期时间（秒）；null 表示默认不过期
  auto_persist: true     # 每次写操作后立即落盘；false 时仅 flush()/close() 时写盘
```

使用方式：

```python
from app.core.cache import get_cache, reset_cache

cache = get_cache()  # 应用级单例，按当前配置创建

cache.set("user:1", {"name": "alice"})  # 写入（使用默认 TTL）
cache.set("captcha:abc", "839201", ttl=300)  # 300 秒后过期
cache.set("flag", True, ttl=None)  # 显式永不过期
cache.get("user:1")  # {'name': 'alice'}；不存在返回 None
cache.get("missing", "default")  # 'default'
cache.exists("user:1")  # True（键存在且未过期）
cache.ttl("captcha:abc")  # 剩余秒数（float）；永不过期返回 None；不存在抛 KeyError
cache.get_or_set("config", lambda: {"v": 1}, ttl=60)  # 存在则返回，否则调用工厂并写入
cache.delete("user:1")  # 删除成功返回 True
cache.keys() / cache.items() / cache.values()  # 当前未过期条目
cache.flush()  # 手动落盘（auto_persist=false 时使用）
cache.clear()  # 清空（同时清空 JSON 文件）
```

实现要点：

- **TTL**：`ttl` 支持秒数（`int`/`float`）或 `timedelta`；不传时使用 `default_ttl`，显式 `ttl=None` 表示永不过期，`ttl <= 0` 等价于删除。`ttl()` 返回剩余有效秒数。
- **持久化格式**：`{"version": 1, "entries": {"<key>": {"value": ..., "expires_at": <Unix 秒或 null>}}}`。写入时按剩余 TTL 计算绝对过期时间；启动加载时跳过已过期条目，未过期条目按剩余 TTL 恢复，不会重置过期时间。
- **原子写入**：先写入同目录临时文件并 `fsync`，再用 `os.replace` 替换，避免进程异常退出导致 JSON 损坏；文件损坏或结构非法时记录警告并以空缓存启动，不会阻塞应用。
- **值的类型**：开启持久化时值必须是 JSON 可序列化类型（`dict` / `list` / `str` / `int` / `float` / `bool` / `None`），否则 `set` 抛 `TypeError` 且不会写入内存。
- **键**：必须是非空 `str`。
- **并发**：单进程内线程安全（`RLock` 保护写入与落盘）；每个进程各自持有内存副本，多进程/多实例请使用 Redis 等集中式缓存。
- **测试**：`tests/conftest.py` 通过 `APP_CACHE__PERSIST=false` 关闭落盘，并在每个测试前后调用 `reset_cache()` 隔离缓存单例。

## 错误响应格式

```json
{
  "code": "not_found",
  "message": "User 1 not found"
}
```

校验错误额外带 `detail` 字段。业务代码中抛出 `app.core.exceptions` 下的 `NotFoundError`、`ConflictError`、`ForbiddenError`、`UnauthorizedError`、`InvalidCredentialsError`、`TokenExpiredError`、`TokenInvalidError`、`TokenRevokedError` 或 `AppError` 子类即可。

## 后续可扩展

- 使用 Alembic 管理数据库迁移，替代启动时的 `create_all`。
- 新增业务模块时，按 `model -> schema -> repository -> service -> endpoint` 顺序添加，并在 `app/api/v1/router.py` 注册路由。

## License

本项目采用 [MIT + No Capture License（MITNC-1.1）](https://github.com/the-shop/mitnc/blob/v1.1/LICENSE)，完整条款见仓库根目录的 [`LICENSE`](LICENSE) 文件（`SPDX-License-Identifier: LicenseRef-MITNC-1.1`），`pyproject.toml` 中已按 PEP 639 声明 `license = "LicenseRef-MITNC-1.1"` 与 `license-files = ["LICENSE"]`。

- 这是 **source-available** 许可证，并非 OSI 开源许可证（GitHub 上显示为 `Other`）。
- 对非排除主体（Excluded Party）授予与 MIT 同等的使用、复制、修改、合并、发布、分发、再许可和销售权利；商业使用、fork 与转售均免费。
- 排除主体指：在公开第三方作品上训练通用大模型，并（一）对公众限制或降级合法科研/软件/安全/AI 研究能力而内部模型不受限，或（二）将前沿模型或能力档位只开放给邀请制/筛选制/政府指定/独家合作方而不向公众提供同等能力的主体。停止相关行为并连续 30 天可公开验证后，权利自动恢复。
- 再分发时必须保留版权声明、完整许可证文本与 SPDX 标识；排除主体不获得任何授权。
