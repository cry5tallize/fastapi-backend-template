# fastapi-demo

基于 FastAPI + SQLAlchemy(async) + Pydantic v2 的规范化 Web 项目模板：使用 YAML 管理配置，默认 SQLite，可一行配置切换 PostgreSQL，内置基于 loguru 的控制台 + 文件双写日志。

## 项目结构

```text
fastapi-demo/
├── app/
│   ├── main.py                 # 应用入口：create_app、中间件、路由/异常注册
│   ├── api/
│   │   ├── deps.py             # 通用依赖注入（数据库会话、Service 等）
│   │   └── v1/
│   │       ├── router.py       # v1 路由汇总
│   │       └── endpoints/      # 接口层：health.py、users.py
│   ├── core/
│   │   ├── config.py           # YAML + 环境变量配置（pydantic-settings）
│   │   ├── logging.py          # 日志封装（loguru）：控制台 + 文件双写、轮转、彩色输出
│   │   ├── clock.py            # now_ms()：UTC 毫秒时间戳（13 位）
│   │   ├── exceptions.py       # 业务异常与统一异常处理
│   │   └── security.py         # 密码哈希等安全工具
│   ├── db/
│   │   ├── base.py             # ORM 基类
│   │   ├── mixins.py           # TimestampMixin（毫秒时间戳）+ SoftDeleteMixin（软删除）
│   │   ├── session.py          # 按驱动创建异步引擎 + 会话依赖 get_db
│   │   └── init_db.py          # 开发环境建表
│   ├── models/                 # SQLAlchemy ORM 模型
│   ├── schemas/                # Pydantic 请求/响应模型
│   ├── repositories/           # 数据访问层（只做 CRUD）
│   └── services/               # 业务逻辑层（校验、编排）
├── config/
│   ├── config.yaml             # 基础配置（默认 sqlite），所有环境共享
│   ├── config.dev.yaml         # 开发环境覆盖（APP_ENV=dev，默认）
│   ├── config.prod.yaml        # 生产环境示例（APP_ENV=prod，使用 postgres）
│   └── config.local.yaml.example  # 本地私有配置示例（复制为 config.local.yaml）
├── tests/                      # pytest + httpx 异步测试
├── pyproject.toml              # 依赖与工具配置（uv / ruff / pytest）
├── uv.lock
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

- Swagger 文档: http://127.0.0.1:8000/docs
- ReDoc 文档: http://127.0.0.1:8000/redoc
- 健康检查: http://127.0.0.1:8000/api/v1/health

## 常用命令

```bash
uv run pytest          # 运行测试
uv run ruff check .    # 代码检查
uv run ruff format .   # 代码格式化
uv sync --upgrade      # 升级所有依赖到最新版本
```

## 配置管理（YAML）

配置加载顺序（优先级从高到低，后者被前者覆盖）：

1. 显式传参 `Settings(...)`
2. 环境变量，前缀 `APP_`，嵌套字段用 `__` 分隔
3. `APP_CONFIG_FILE` 指定的 YAML 文件（可选，深度合并覆盖）
4. `config/config.<APP_ENV>.yaml` 环境配置文件（默认 `APP_ENV=dev`）
5. `config/config.yaml` 基础配置（必须存在）
6. 代码中的默认值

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

## 接口一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/health` | 健康检查 |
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

## 错误响应格式

```json
{
  "code": "not_found",
  "message": "User 1 not found"
}
```

校验错误额外带 `detail` 字段。业务代码中抛出 `app.core.exceptions` 下的 `NotFoundError`、`ConflictError` 或 `AppError` 子类即可。

## 后续可扩展

- 使用 Alembic 管理数据库迁移，替代启动时的 `create_all`。
- 新增业务模块时，按 `model -> schema -> repository -> service -> endpoint` 顺序添加，并在 `app/api/v1/router.py` 注册路由。
