![License](https://img.shields.io/badge/license-MIT-blue)
# Django 博客系统（工程化改造版）

一个基于 Django 的多用户博客系统，支持个人站点、文章分类/标签/归档、评论树、点赞点踩、验证码登录与后台管理。

> 项目起源于课程示例。本仓库保留原始业务功能，重点记录后续的安全修复、性能优化、并发控制、缓存与测试改造。

## 技术栈

- Python 3.13 / Django 5.2
- MySQL 8
- Redis + django-redis
- waitress + WhiteNoise
- Bootstrap 3 / jQuery
- python-dotenv

## 功能

- 用户注册 / 登录 / 图形验证码 / 修改密码
- 多用户独立个人站点，自定义站点名称、标题、主题
- 文章发布、编辑、删除；分类、标签、按月归档
- 文章搜索、分页
- 评论树、点赞 / 点踩
- 后台文章与评论管理
- 首页文章榜、获赞榜、活跃度榜
- 站点侧边栏标签云、分类、归档

## 工程亮点

### 1. 安全

- 删除接口增加对象级归属校验，修复 IDOR 越权：
  `filter(id=..., blog_id=request.user.blog_id)`
- 删除只允许 `POST`，拒绝 `GET` 删除，返回 405
- 删除失败统一返回 404，避免泄露“对象存在但无权限”
- 删除按钮改为带 `{% csrf_token %}` 的表单
- `set_avatar` 补充 `@login_required`
- 配置与代码分离：`SECRET_KEY`、数据库密码、`DEBUG` 全部走环境变量
- `.env` 不进入版本库；生产配置下安全项 `check --deploy` 清零
- 富文本白名单清洗（`app01/sanitizer.py`）：按标签 / 属性白名单过滤，
  拦 `javascript:` / `data:` / `vbscript:` 协议，剥离全部 `on*` 事件属性与内联样式，
  覆盖 `<img onerror>`、`<svg onload>`、`<iframe>` 等存储型 XSS 变体
  （原来只删 `<script>`，黑名单必漏）
- 图形验证码一码一用（`session.pop`）+ 180 秒有效期 + 响应头 `no-store`；
  未取验证码直接 POST 登录不再因 `None.upper()` 返回 500
- 登录 `next` 参数走 `url_has_allowed_host_and_scheme`，修复开放重定向
- 评论接口：`@require_POST`、内容非空与长度校验、文章存在性校验（返回 404 而非外键 500）、
  同一用户每分钟 10 条限速；评论创建与计数自增放在同一事务内
- 修改密码后调用 `update_session_auth_hash`，当前会话不再被强制下线；
  新密码走 `validate_password` 强度校验
- 资料修改校验失败提前返回，不再"报错但仍然写库"；手机号 / 邮箱正则改为
  `fullmatch`，避免前缀匹配绕过
- `media` 路由只在 `DEBUG=True` 时挂载，生产交给 Nginx，杜绝任意文件读取

### 2. 性能

- 首页从“全量查询”改为 `select_related + Paginator`
- 实测（185 篇文章）：
  - 改造前：371 条 SQL，264 ms
  - 改造后：冷缓存 7 条 SQL，缓存命中 2 条，约 5 ms
  - 注：测试里未携带 session cookie；真实登录态请求会多 1 条 session 查询，
    实测冷缓存 9 条、缓存命中 2 条
- 站点页删除模板未使用的重复聚合查询：8 条 → 5 条，缓存命中 2 条
- 使用 `assertNumQueries` 把 SQL 条数写成回归测试，防止 N+1 重新出现

### 3. 并发

- 点赞计数从 `article.up_num += 1; save()` 改为：
  `update(up_num=F('up_num') + 1)`
- `UpAndDown` 增加 `UniqueConstraint(fields=['user', 'article'])`
- 点赞顺序改为“先 `create` 占位，再原子自增”，并包在 `transaction.atomic()` 中
- 重复点赞由数据库唯一约束兜底，返回明确的业务错误码

### 4. 缓存

- Redis 缓存首页排行榜与站点侧边栏
- 排行榜 key 带版本号：`user_rank:v{version}:{limit}`
- 文章 / 评论 / 点赞 / 分类 / 标签写操作通过 signals 触发版本递增或删除缓存
- 保留 300 秒 TTL 作为兜底，避免异常情况下永久脏数据
- 测试使用 `LocMemCache` 隔离，避免真实 Redis 影响测试结果

### 5. 测试

- 37 个 Django `TestCase`：`tests.py`（业务与缓存）+ `tests_security.py`（安全回归）
- 覆盖：
  - 越权删除、GET 删除、正常删除
  - 密码哈希
  - 首页 SQL 条数（冷 / 热）
  - 站点侧边栏缓存命中与失效
  - 点赞后排行榜版本号变化
  - 富文本白名单清洗（标签、属性、协议、控制字符绕过）
  - 验证码：空会话不崩、一码一用、过期失效
  - 开放重定向拦截与同源放行
  - 评论：GET 拒绝、未登录、空内容、超长、文章不存在、非数字 id、限速、计数一致
  - 改密后会话保持、弱密码拒绝
  - 资料修改校验失败不落库
  - 存储型 XSS 入库后已被剥离
- 测试库由 Django 自动创建 / 销毁，不污染开发数据

## 架构

```mermaid
graph LR
    A[浏览器] --> B[waitress / Nginx]
    B --> C[Django]
    C --> D[(MySQL)]
    C --> E[(Redis)]
    C --> F[static / media]
```

## 目录结构

```text
blog/
├── app01/
│   ├── migrations/
│   ├── templatetags/
│   │   └── mytag.py          # 排行榜、站点侧边栏标签
│   ├── cache_utils.py        # 缓存 key 与版本号
│   ├── signals.py            # 写操作后的缓存失效
│   ├── sanitizer.py          # 富文本白名单清洗（防存储型 XSS）
│   ├── models.py
│   ├── views.py
│   ├── tests.py              # 业务与缓存测试
│   └── tests_security.py     # 安全回归测试
├── blog/
│   ├── settings.py
│   └── urls.py
├── templates/
├── static/
├── manage.py
├── .env.example
└── requirements.txt
```

## 快速启动

### 1. 安装依赖

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 2. 配置环境变量

```powershell
copy .env.example .env
```

编辑 `.env`，至少填写：

```ini
DJANGO_SECRET_KEY=生成一串随机字符串
DJANGO_DEBUG=1
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost

DB_NAME=blog_dev
DB_USER=root
DB_PASSWORD=你的数据库密码
DB_HOST=127.0.0.1
DB_PORT=3306

REDIS_URL=redis://127.0.0.1:6379/1
```

### 3. 初始化数据库

```powershell
python manage.py migrate
```

### 4. 启动 Redis

```powershell
redis-cli ping
# PONG
```

### 5. 启动开发服务器

```powershell
python manage.py runserver 127.0.0.1:8000
```

## 测试

```powershell
python manage.py test app01 --noinput
```

期望：

```text
Ran 37 tests in 1.9s
OK
```

## 生产模式运行

```powershell
python manage.py collectstatic --noinput
waitress-serve --listen=127.0.0.1:8000 --threads=8 `
  blog.wsgi:application
```

临时公网演示可使用 Cloudflare Tunnel：

```powershell
cloudflared tunnel --url http://127.0.0.1:8000 --no-autoupdate
```

> 临时 `trycloudflare.com` 地址仅用于演示，重启后会变化，不建议作为长期简历链接。

## 设计取舍

- **404 而不是 403**：不向攻击者泄露“对象存在但无权限”
- **`blog_id` 而不是 `blog`**：直接读外键列，少一次查询，空值也不会抛异常
- **`F()` 而不是 `obj.x += 1`**：把自增交给数据库，避免读改写竞态
- **唯一约束而不是应用层查重**：把原子性交给数据库
- **版本号而不是 `delete_pattern`**：避免 `SCAN` 全库扫描，失效成本 O(1)
- **测试用 LocMemCache**：避免真实 Redis 中的缓存让测试结果依赖执行顺序

## 已知限制

- 服务端渲染，暂未提供 DRF / REST API
- 未引入 Docker、CI/CD
- 未做真实高并发压测，性能数据来自本地测量
- 测试覆盖核心路径，未统计整体覆盖率
- 限速用进程内 / Redis 的固定窗口计数，窗口边界存在最多 2 倍突刺，未做滑动窗口
- 富文本清洗用 BeautifulSoup 白名单实现，未使用 `nh3` / `bleach` 这类 C/Rust 加速库
- 生产部署方案已整理，但公网演示使用临时隧道
- 媒体文件存储在本机磁盘，未接入对象存储

## Roadmap

- [ ] DRF 接口化，前后端分离
- [ ] Docker Compose 一键启动
- [ ] GitHub Actions 自动跑测试
- [ ] 真实压测与性能报告
- [ ] Nginx + Gunicorn + systemd 正式部署
