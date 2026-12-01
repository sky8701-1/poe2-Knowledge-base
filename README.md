# poe2-knowledge-engine

PoE2 结构化知识库与做装词缀引擎（v2）：基于强类型关系表（移除旧版宽表 JSONB）、支持按游戏版本追溯来源、提供精准词缀池权重计算与通货/预兆做装模拟 API，以及机制文档检索。

## 目标版本

当前默认目标版本：**0.5.5e**（league: Runes of Aldur v0.5）。主数据源：`poe2db.tw`（限速抓取，落盘本地快照与规范化强类型 JSONL）。

## 分层架构

- **原始层**：`data/raw/`（不入 Git）——页面 HTML 快照、抓取时间与内容哈希
- **规范层**：`pipelines/models/` Pydantic v2 强类型行契约；`knowledge/` 机制与补丁 Markdown
- **服务层**：SQLAlchemy Core 强类型关系表（23 张表，面向 PostgreSQL 构建）+ 文档切片检索
- **应用层**：FastAPI 查询与做装计算引擎（`app/crafting/` + `app/api/`）；`pke` 命令行数据管道

## 目录

```
app/            # FastAPI：api / crafting / domain / retrieval
pipelines/      # collectors(领域解析) / models(强类型契约) / sources(抓取) / publish(批量幂等入库)
migrations/     # Alembic 数据库迁移（含 0002 关系化重构迁移）
knowledge/      # mechanics / patch_notes 的 Markdown 文档
evals/          # 人工核对评测集与指标
docs/           # 工程架构手册（docs/ARCHITECTURE.md）与领域设计文档
tests/          # 单元与端到端集成测试
data/           # raw / normalized（不入 Git）
```

> 完整的项目工程构成、模块职责、23 张关系表映射与做装引擎内部机制详见 **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**；AI 协作与研发约束见 **[AGENTS.md](AGENTS.md)**。

## 快速开始

```bash
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Linux / macOS: . .venv/bin/activate
pip install -e ".[dev]"

# 1. 采集与解析（Phase A: 基底 + 词缀池 + 通货/精华/预兆/符文/重铸配方；可加 --phase all 含技能/暗金/天赋）
pke collect poe2db --phase A --include-aliases

# 2. 强类型校验
pke validate --data-dir data/normalized/v2

# 3. 数据库迁移并批量幂等发布入库、激活版本（需配置 DATABASE_URL 指向 PostgreSQL）
alembic upgrade head
pke publish --data-dir data/normalized/v2 --version 0.5.5e --league "Runes of Aldur" --activate

# 4. 启动 API 服务
uvicorn app.main:app --reload
```

## 核心 API

- `GET /healthz`：服务健康检查
- `GET /v1/releases`：已发布游戏版本与当前激活版本列表
- `GET /v1/entities/{entity_type}/{entity_slug}`：实体全量强类型详情（基底、暗金、通货、宝石 1–40 级数值、天赋、关联边）
- `GET /v1/search?q=...`：中英双语与别名实体检索
- `GET /v1/docs/search?q=...`：机制与补丁 Markdown 切片检索
- `GET /v1/crafting/mod-pool?base_item=...&ilvl=...`：指定基底与物品等级的精确词缀池、装备内 Tier 阶梯、T1 门槛与前/后缀权重概率
- `POST /v1/crafting/simulate-step`：单步做装模拟（支持高阶/完美通货 `min_mod_ilvl` 过滤、左旋/右旋预兆、同质化标签定向、削切移除最低 `req_ilvl` 词缀、精华必出词缀与瓦尔宝珠腐化）

## 权威顺序

游戏原始数据/官方公告优先；第三方数据库补充与交叉核对；社区攻略仅作带作者与日期的观点。来源优先级不代替逐条校验。
