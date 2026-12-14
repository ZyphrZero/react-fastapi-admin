<div align="center">

# react-fastapi-admin

<p>
  <strong>简体中文</strong> · <a href="./README.en.md">English</a>
</p>

<p>
  <strong>一个基于 FastAPI + React + shadcn/ui 的现代化后台管理系统</strong>
</p>

**Go 重构版本（Go + Gin + GORM + MyGo 桌面端 + React + Vite + npm）**：https://github.com/ZyphrZero/react-go-admin

<p>
  默认以 SQLite 开箱启动，采用显式运维命令管理迁移与基础数据；内置 JWT 双令牌认证与自主注册开关、RBAC 权限治理、全链路追踪与审计工作台、系统运行期设置、文件/图像上传，以及按需启用的 Redis / MinIO / TaskIQ 扩展。
</p>

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.165+-009688?logo=fastapi&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-19-149ECA?logo=react&logoColor=white">
  <img alt="Vite" src="https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-blue">
</p>

<p>
  <a href="#项目亮点">项目亮点</a> ·
  <a href="#功能模块">功能模块</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#可选扩展">可选扩展</a> ·
  <a href="#访问入口">访问入口</a> ·
  <a href="#配置说明">配置说明</a> ·
  <a href="#开发说明">开发说明</a>
</p>

</div>

## 项目亮点

<table>
  <tr>
    <td width="33%">
      <strong>显式运维命令</strong><br>
      数据库迁移升级（Aerich）、基础数据种子与 API 目录同步统一由 <code>python -m app</code> 显式执行，服务启动职责清晰。
    </td>
    <td width="33%">
      <strong>认证与 RBAC 治理</strong><br>
      JWT Access Token + HttpOnly Refresh Cookie 双令牌体系，支持自主注册开关、公开短 UID 与按模块聚合的菜单/API 权限配置。
    </td>
    <td width="33%">
      <strong>现代化全栈工具链</strong><br>
      后端采用 FastAPI + Granian + orjson + 纯 ASGI 中间件 + Ruff；前端采用 React 19 + Vite 8（Rolldown / Oxc）+ ky + ECharts 6 + Oxlint / Oxfmt。
    </td>
  </tr>
  <tr>
    <td width="33%">
      <strong>链路追踪与审计工作台</strong><br>
      <code>X-Request-Id</code> 全链路透传并关联日志；审计日志独立留存查询参数、请求体、请求/响应头与错误信息，支持游标分页、详情排查与导出。
    </td>
    <td width="33%">
      <strong>高效后台交互壳层</strong><br>
      支持多标签页管理、<code>Ctrl+K</code> / <code>Cmd+K</code> 全局命令面板、侧边栏宽度拖拽、浅色/深色主题切换、登录图自定义与 WebP 头像裁剪。
    </td>
    <td width="33%">
      <strong>轻量核心与可选扩展</strong><br>
      核心依赖保持精简，按需通过可选依赖启用 Redis 缓存、MinIO 对象存储与 TaskIQ 异步/定时任务，并提供 <code>/health/deps</code> 依赖探针。
    </td>
  </tr>
</table>

## 预览图

![登录页浅色与暗黑模式对角预览](./docs/images/login_light_dark_diagonal_preview.png)  
![工作台浅色与暗黑模式对角预览](./docs/images/dashboard_light_dark_diagonal_preview.png)

## 技术栈

| 层级 | 技术 |
| --- | --- |
| Backend | FastAPI, Granian, Tortoise ORM 1.1, Aerich, Pydantic Settings, orjson, Loguru, PyJWT, bcrypt, Pillow |
| Optional Infra | Redis (`redis[hiredis]`), MinIO, TaskIQ (`taskiq-redis`) |
| Frontend | React 19, Vite 8 (Rolldown / Oxc / Lightning CSS), shadcn/ui, Tailwind CSS 4, React Router 7, ky, ECharts 6, Lucide |
| Database | SQLite 默认（`aiosqlite`），可按需切换 MySQL（`aiomysql`） / PostgreSQL（`asyncpg`） |
| Toolchain | uv, Ruff, pytest, pnpm, Oxlint, Oxfmt |

## 功能模块

- **认证与注册**：支持账号登录、可动态启闭的用户自主注册（`/register`）、密码强度策略校验、JWT 访问令牌无感刷新、登录页主视觉自定义与明暗主题切换。
- **工作台与布局壳层**：工作台基于 ECharts 展示近 7 天审计趋势、模块热度与状态分布；全局壳层内置多标签页（支持关闭其他/左侧/右侧/全部）、侧边栏折叠与宽度调节以及 `Ctrl+K` / `Cmd+K` 命令面板。
- **用户与角色管理**：用户配备 10 位无歧义公开短 UID，支持后台双重 ID/UID 搜索、超管开关与角色分配；角色管理提供可扩展的模块化菜单权限与 API 权限配置器。
- **API 管理与审计日志**：支持自动同步声明式应用路由并保留自定义标记（`is_customized`）；审计日志记录 `request_id`、路由路径、查询参数、请求体、请求/响应头、响应状态与错误信息，支持多条件筛选、游标分页、详情抽屉及导出下载。
- **系统设置与个人中心**：系统设置分为「基础与外观」「日志配置」「安全策略」「存储设置」四大模块并支持运行期生效；个人中心隔离内部自增 ID，支持资料维护、密码修改与头像裁剪（自动转码 WebP）。

## 项目结构

```text
.
├── app/                      # FastAPI 后端代码
│   ├── api/                  # API 目录与 v1 路由（base/users/roles/apis/auditlog/upload/system_settings）
│   ├── controllers/          # 控制层入口
│   ├── services/             # 业务服务层（认证、用户、角色、API、审计、健康检查、系统设置、上传）
│   ├── repositories/         # 数据仓储层
│   ├── models/               # Tortoise ORM 模型（统一 sys_* 表前缀）与软删除基类
│   ├── schemas/              # Pydantic 请求/响应模型
│   ├── core/                 # 纯 ASGI 中间件、权限依赖、事务、异常、缓存与引导流程
│   ├── settings/             # 环境变量校验与配置管理
│   ├── taskiq/               # 可选 TaskIQ Broker / Scheduler 封装
│   ├── tasks/                # 异步与定时任务（如 MinIO 临时桶过期对象清理）
│   ├── utils/                # 日志、JWT、密码、JSON、Redis、MinIO 工具
│   ├── tests/                # pytest 后端测试套件
│   ├── application.py        # FastAPI 应用工厂、健康探针与 SPA 静态托管
│   ├── asgi.py               # ASGI 应用入口
│   └── cli.py                # 统一 CLI 入口（serve / bootstrap / db upgrade|seed|sync）
├── migrations/               # 已提交的 Aerich 数据库迁移历史
├── deploy/                   # Docker Compose、环境变量模板与安装脚本
├── web/                      # React + Vite 前端代码
│   └── src/
│       ├── api/              # API 模块封装（基于 ky，统一 /api/v1 前缀）
│       ├── components/       # Layout 壳层（侧边栏/标签栏/命令面板）、通用组件与 shadcn/ui
│       ├── pages/            # Login / Dashboard / User / Role / Api / AuditLog / SystemSettings / Profile
│       ├── router/           # 懒加载路由与权限守卫
│       ├── hooks/            # 自定义 Hooks
│       ├── lib/              # 样式与公共辅助
│       └── utils/            # 请求封装、错误处理、会话与权限工具
├── Dockerfile                # 前后端一体化多阶段构建镜像
├── pyproject.toml            # Python 依赖、可选 extras、Ruff / pytest / Aerich 配置
└── .env.example              # 环境变量完整示例
```

## 快速开始

### 环境要求

- Python 3.11+（推荐使用 `uv`）
- Node.js 20.19+ / 22.12+（Vite 8 要求）
- pnpm

### 1. 克隆项目

```bash
git clone https://github.com/ZyphrZero/react-fastapi-admin.git
cd react-fastapi-admin
```

### 2. 准备环境变量

Linux / macOS：

```bash
cp .env.example .env
```

PowerShell：

```powershell
Copy-Item .env.example .env
```

推荐先确认以下核心配置：

```env
APP_ENV=dev
PORT=9999
DB_CONNECTION=sqlite
DB_FILE=db.sqlite3
INITIAL_ADMIN_USERNAME=admin
INITIAL_ADMIN_PASSWORD=
```

> `INITIAL_ADMIN_PASSWORD` 为空时，首次执行引导会自动生成 12 位包含数字与符号的一次性管理员密码，并仅在控制台输出一次。  
> 生产环境（`APP_ENV=prod`）必须显式配置至少 32 个字符的随机 `SECRET_KEY`（可用 `openssl rand -hex 32` 生成），且必须关闭 `DEBUG`。

### 3. 启动后端

推荐使用 `uv`：

```bash
uv sync
uv run python -m app bootstrap
uv run python -m app serve
```

如果你已经激活虚拟环境，也可以直接运行：

```bash
python -m app bootstrap
python -m app serve
```

首次初始化或数据库变更后，通过 `python -m app` 显式执行运维命令：

- `python -m app db upgrade`：应用已提交的 Aerich 数据库迁移
- `python -m app db seed`：写入默认角色、初始超级管理员与默认权限
- `python -m app db sync`：从声明式应用路由同步 API 元数据目录
- `python -m app bootstrap`：依次执行迁移、种子、目录同步与默认角色权限绑定

### 4. 启动前端

```bash
cd web
pnpm install
pnpm dev
```

前端客户端显式使用 `/api/v1` 作为接口前缀；Vite 开发服务器默认运行在 `http://127.0.0.1:5173`，并将以下路径原样代理到后端：

- `/api` -> `http://127.0.0.1:9999/api`
- `/static` -> `http://127.0.0.1:9999/static`

## 可选扩展

核心依赖默认仅安装 SQLite 运行时，数据库驱动与外部基础设施均通过 `pyproject.toml` 的 `[project.optional-dependencies]` 按需安装，所有开关默认关闭且客户端懒加载，未启用时不会发起连接：

| Extra | 安装命令 | 用途与说明 |
| --- | --- | --- |
| `mysql` | `uv sync --extra mysql` | MySQL 驱动（`tortoise-orm[aiomysql]` + `cryptography`），`DB_CHARSET` 强制要求为 `utf8mb4` |
| `postgres` | `uv sync --extra postgres` | PostgreSQL 驱动（`tortoise-orm[asyncpg]`） |
| `redis` | `uv sync --extra redis` | Redis 客户端（`redis[hiredis]`），开启 `REDIS_ENABLED=true` 后启用认证用户缓存等能力 |
| `minio` | `uv sync --extra minio` | MinIO 对象存储客户端，开启 `MINIO_ENABLED=true` 后启用默认桶/临时桶管理，启动不可达时降级运行 |
| `taskiq` | `uv sync --extra taskiq` | 基于 Redis 的原生异步任务队列与定时调度（`taskiq` + `taskiq-redis`），内置每日 03:30 清理 `app-tmp` 过期对象 |
| `infra` | `uv sync --extra infra` | 一次性安装 `redis` + `minio` + `taskiq` 全部基础设施扩展 |

> 启用 TaskIQ 时：开发环境可将 `TASKIQ_AUTOSTART=true` 随后端内嵌拉起 worker 与 scheduler；生产环境建议保持 `TASKIQ_AUTOSTART=false`，以独立进程或容器运行：
>
> ```bash
> uv run python -m taskiq worker app.taskiq.broker:broker app.tasks.cleanup_tasks
> uv run python -m taskiq scheduler app.taskiq.broker:scheduler app.tasks.cleanup_tasks
> ```

## 访问入口

| 入口 | 地址 | 说明 |
| --- | --- | --- |
| 后端服务 | `http://127.0.0.1:9999` | 开发模式根路径重定向至 `/docs`；生产模式检测到 `web/dist` 时直接托管前端 SPA |
| API 文档 | `http://127.0.0.1:9999/docs` | Swagger UI（已启用 `persistAuthorization` 持久化认证） |
| OpenAPI | `http://127.0.0.1:9999/openapi.json` | OpenAPI 3 Schema |
| 存活检查 | `http://127.0.0.1:9999/health` | 返回应用名称、版本与运行环境 |
| 依赖探测 | `http://127.0.0.1:9999/health/deps` | 按开关探测 `db` / `redis` / `minio` 状态（`ok` / `err` / `skip`），异常返回 503 |
| 前端开发地址 | `http://127.0.0.1:5173` | Vite 8 开发服务器 |

默认管理员说明：

- 用户名默认为 `admin`（由 `INITIAL_ADMIN_USERNAME` 控制）
- 密码由 `INITIAL_ADMIN_PASSWORD` 决定；留空时请从首次 `bootstrap` 控制台输出中复制一次性密码

## 常用命令

### 后端

```bash
uv sync
uv run python -m app bootstrap
uv run python -m app serve
uv run python -m pytest app/tests
uv run python -m pytest app/tests/test_log_system.py
uv run python -m pytest -m integration          # 联调外部 MySQL / PostgreSQL / Redis / MinIO 时使用
uv run ruff check .
uv run ruff format --check .
```

### 前端

```bash
cd web
pnpm install
pnpm dev
pnpm lint
pnpm format:check
pnpm format
pnpm build
```

### 数据库与迁移

```bash
uv run python -m app db upgrade
uv run python -m app db seed
uv run python -m app db sync
uv run python -m app bootstrap
uv run aerich migrate --name <change_summary>   # 修改 app/models/ 后生成新迁移文件
```

## 配置说明

`.env.example` 已提供带注释的完整示例，以下为最常用的环境变量：

| 配置项 | 说明 | 默认值 |
| --- | --- | --- |
| `APP_ENV` | 运行环境，支持 `dev` / `prod` | `dev` |
| `HOST` | 服务监听地址 | `0.0.0.0` |
| `PORT` | 服务端口 | `9999` |
| `DB_CONNECTION` | 数据库类型，支持 `sqlite` / `mysql` / `postgres` | `sqlite` |
| `DB_FILE` | SQLite 数据库文件名 | `db.sqlite3` |
| `DB_CHARSET` / `DB_DATABASE_SCHEMA` | MySQL 字符集（强制 `utf8mb4`） / PostgreSQL Schema | `utf8mb4` / `public` |
| `INITIAL_ADMIN_USERNAME` | 初始管理员用户名 | `admin` |
| `INITIAL_ADMIN_PASSWORD` | 初始管理员密码，留空则首次引导自动生成 | 空 |
| `SECRET_KEY` | 应用密钥（至少 32 字符，生产环境必须显式配置） | 开发环境留空自动生成 |
| `REGISTRATION_ENABLED` | 是否开放用户自主注册（也可在系统设置页面实时切换） | `false` |
| `RATE_LIMIT_ENABLED` | 是否启用请求频率限制 | `true` |
| `IP_WHITELIST` | IP 白名单，逗号分隔；留空不启用 | 空 |
| `REDIS_ENABLED` | 是否启用 Redis（需安装 `redis` extra） | `false` |
| `MINIO_ENABLED` | 是否启用 MinIO 对象存储（需安装 `minio` extra） | `false` |
| `TASKIQ_AUTOSTART` | 是否随后端内嵌启动 TaskIQ（生产环境保持 `false`） | `false` |

## 开发说明

### 数据库与迁移规范

- 默认使用根目录 `db.sqlite3`；切换 MySQL / PostgreSQL 需安装对应 extra 并在 `.env` 中配置连接参数。
- 脚手架内置表统一采用 `sys_` 前缀（`sys_user`、`sys_role`、`sys_api`、`sys_audit_log`、`sys_rate_limit_bucket`、`sys_system_setting`），避免 SQL 保留字冲突并与业务表隔离。
- 修改 `app/models/` 后请使用 `uv run aerich migrate` 生成迁移文件，并将 `migrations/models/*.py` 与代码一并提交，至少执行一次 `uv run python -m app db upgrade` 验证。

### 分层与运行时行为

- 后端按 `api/v1`（路由）-> `controllers` / `services`（业务编排）-> `repositories`（数据访问）-> `models`（ORM）组织职责。
- 中间件均基于纯 ASGI 实现，涵盖 `X-Request-Id` 追踪、数据库连接上下文、访问日志、HTTP 审计日志与后台任务回收，并针对 422 参数校验提供中文可读错误输出。
- 应用启动时仅负责加载配置、连接数据库、初始化运行期设置与可选 MinIO 桶检查（不可达时降级启动），不隐式执行迁移或数据种子。
- 本地上传文件默认存放在 `storage/` 并挂载至 `/static`。

## Docker 说明

- `Dockerfile`：前端构建（Node + pnpm）+ 后端运行（Python 3.11）的多阶段一体化镜像
- `deploy/.env.example`：Docker 环境变量示例
- `deploy/docker-compose.yml`：应用容器 + PostgreSQL 16 的编排配置
- `deploy/install.sh`：一键安装与运维脚本（支持 `install` / `upgrade` / `logs` / `down`）

### 部署定位

- 单个应用容器同时提供构建后的前端 SPA 与后端 API
- PostgreSQL 通过 Compose 编排启动并带健康检查
- 访问根路径即可进入管理界面，`<base_url>/docs` 仍可访问 OpenAPI 文档

### 一键安装

```bash
cd deploy
chmod +x install.sh
./install.sh
```

脚本会自动完成以下操作：

- 从 `deploy/.env.example` 生成 `deploy/.env`
- 自动填充随机 `SECRET_KEY`、数据库密码与初始管理员密码
- 构建并启动容器，等待 `/health` 就绪
- 执行 `python -m app bootstrap` 并打印访问地址与管理员账号

日常运维子命令：

```bash
./install.sh upgrade   # 重新构建容器并执行 db upgrade
./install.sh logs      # 跟踪 api 容器日志
./install.sh down      # 停止并移除容器
```

### 手动部署

```bash
cd deploy
cp .env.example .env
# 编辑 .env 中的 SECRET_KEY、POSTGRES_PASSWORD 等敏感配置
docker compose --env-file .env up -d --build
```

首次初始化数据库、默认角色、管理员账号与 API 元数据：

```bash
docker compose --env-file .env exec api python -m app bootstrap
```

后续升级数据库迁移：

```bash
docker compose --env-file .env exec api python -m app db upgrade
```

查看服务状态与日志：

```bash
docker compose --env-file .env ps
docker compose --env-file .env logs -f api
```

## License

本项目基于 [MIT](./LICENSE) 协议开源。
