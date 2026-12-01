# AGENTS.md —— `poe2-knowledge-engine` 协作规范

本文档定义 AI Agent 在本仓库工作时的架构边界、领域红线与交付标准。
涉及完整目录拓扑、23 张关系表字段映射、数据流与引擎内部机制时，**请按需读取 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**，不要凭猜测修改跨层逻辑。

---

## 1. 项目速览与权威契约源

- **项目定位**：《流放之路 2》（PoE2）版本化强类型关系知识库 + 词缀池权重计算与通货/预兆做装模拟 API（当前默认目标版本：`0.5.5e`）。
- **核心技术栈**：Python `>= 3.11` · `FastAPI` · `SQLAlchemy 2.0 Core`（不使用 ORM Session）· `Alembic` · `Pydantic v2` · `PostgreSQL`（`psycopg` v3）。
- **唯一契约权威**：
  1. **离线 JSONL 数据契约**：`pipelines/models/`（19 类 Pydantic v2 行模型与 `RelationalBundle`）。
  2. **数据库表结构契约**：`app/db.py`（SQLAlchemy Core `metadata` 23 张表）+ `migrations/versions/`。
  3. **工程文档入口**：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)（架构全貌）、[docs/DATA_NOTES.md](docs/DATA_NOTES.md)（数据覆盖与已知缺口）。

---

## 2. 数据库规范（PostgreSQL 单方言演进）

- **单方言目标**：本项目数据库标准已确立为 **PostgreSQL 单方言**。
- **渐进演进策略**：
  - 所有**新增或修改**的建表、索引、SQL 查询、批量 Upsert 与集成测试，直接面向 PostgreSQL 原生特性编写（如 `ARRAY`、`GIN`、`tsvector`、`pg_trgm`、`postgresql.insert(...).on_conflict_do_update`），**不再为 SQLite 编写任何兼容回退分支或 `with_variant` 胶水代码**。
  - 既有代码中残存的 SQLite 兼容逻辑（如 `app/db.py` 中的 `TextArray`/`FloatArray` 变体、`ingest_relational.py` 与 `retrieval/sql.py` 中的 `sqlite` 方言判断），在后续任务触及对应模块时顺手移除。

---

## 3. 核心架构与领域事实红线

1. **严禁编造或硬编码游戏数值（严格事实溯源）**：
   - 严禁凭模型训练记忆猜测或硬编码 PoE2 的词缀权重、需求物等（`req_ilvl` / `min_mod_ilvl`）、词缀标签、预兆规则或技能逐级数值。
   - 所有业务事实与规则必须可溯源至 `poe2db` 抓取快照（记录 `source_id`）或 `knowledge/` 下的机制/补丁文档。
   - 数据库中缺失某实体或规则时，必须显式报错或返回不确定状态，**禁止新增按名称字符串猜测数值的静默兜底逻辑**（注：`app/crafting/engine.py` 中 `_load_currency_meta` 现有的未知通货名称启发式回退属于历史待清理技术债，严禁继续扩写）。
2. **主键与命名不变量**：
   - 有独立 `poe2db` 页面的实体，主键统一为 `<entity_type>:<poe2db_slug>`（取自 `/us/<Slug>` 规范化小写标识，逻辑见 `app/domain/identifiers.py`）；宝石统一使用 `gem:<slug>`。
   - 无独立页面的子实体（如 `mod_tier`、`crafting_recipe`）必须使用确定性组合键，保证重复采集与导入绝对幂等。
3. **版本隔离不变量**：
   - 除全局目录表 `entity` 与溯源表 `source` 外，所有业务表均以 `game_version` 作为联合主键的一部分；默认查询版本统一通过 `release_state(id=1)` 单行指针读取，严禁在查询中硬编码版本号。
4. **做装词缀池短路规则不可破坏**：
   - `query_mod_pool` 按装备 `mod_pool_tags` 从具体到宽泛依次匹配 `mod_spawn_weight`；一旦命中排在前面的专属标签（**包含 `weight == 0` 显式禁用该基底的情形**），必须立即短路终止后续 `default` 等宽泛标签匹配。

---

## 4. v1 历史遗留模块处理策略

以下路径属于早期 v1（`entity_revision` JSONB 宽表架构）遗留代码，已脱离 v2 主链路：
- `schemas/*.json`
- `pipelines/normalize/`
- `pipelines/validate/`
- `pipelines/publish/ingest.py` 与 `pipelines/publish/enrich.py`

**约束**：新功能严禁往上述目录添加代码；在执行相关模块重构或清理任务时，**允许顺手删除这些 v1 遗留文件及其专属旧单测（如 `tests/test_pipeline.py`）**。

---

## 5. 抓取与数据运维安全边界

- **离线与缓存优先**：开发与调试解析器（`pipelines/collectors/`、`pipelines/sources/`）时，默认基于本地 `data/raw/` 缓存快照或 `tests/` 内的 HTML 夹具验证。
- **高开销/高影响操作需先确认**：
  - 向 `poe2db.tw` 发起大规模外网抓取（尤其是 `pke collect --phase all` 或开启 `--fetch-details`）前，必须先提示并征得用户同意；任何抓取必须通过 `Poe2DbClient` 执行以遵守请求间隔限速。
  - 对目标 PostgreSQL 数据库执行破坏性迁移（`drop` / 清表）或执行 `pke publish ... --activate` 切换当前激活版本前，必须先征得用户确认。

---

## 6. 常用命令与交付验收规范

虚拟环境位于 `.venv/`（Windows PowerShell 下可直接调用 `.\.venv\Scripts\<cmd>.exe`）：

```powershell
# 1. 静态代码与格式检查
.\.venv\Scripts\ruff.exe check .

# 2. 强类型 JSONL 契约与跨表外键校验
.\.venv\Scripts\python.exe -m pipelines.cli validate --data-dir data/normalized/v2

# 3. 单元与集成测试
.\.venv\Scripts\pytest.exe

# 4. 数据库迁移（PostgreSQL）
.\.venv\Scripts\alembic.exe upgrade head
```

### 交付必做检查清单
1. **每次代码修改完成后**，必须执行 `ruff check .`、`pytest` 与 `pke validate`。
2. **Windows 沙盒环境已知限制**：在受限沙盒内运行同步 `fastapi.testclient.TestClient`（如 `tests/test_health.py`、`tests/test_relational_and_crafting.py`）会因 `anyio` 底层 `socketpair` 限制而挂起。若在沙盒内执行测试，请显式排除挂起文件先跑完其余测试，并在汇报中**严格区分“沙盒内已实测通过”与“需宿主机补跑的用例”**。
3. **文档同步义务**：凡涉及目录增删、表结构变更、CLI 参数调整或 API 路由变动，必须在同一次任务中同步更新 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 与 [README.md](README.md)。
