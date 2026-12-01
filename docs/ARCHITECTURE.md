# PoE2 知识库与做装引擎 —— 项目工程架构手册

> 适用代码版本：`v0.2.0`（v2 关系化重构后落地代码）
> 默认游戏目标版本：`0.5.5e`（Runes of Aldur）
> 关联设计文档：`docs/关系化重构与做装词缀引擎设计_2026-11-30.md`、`docs/DATA_NOTES.md`

本文档是面向工程研发与 AI 协作的**项目自身构成知识库**，全面说明目录拓扑、各模块职责、端到端数据流、23 张关系表的实际落地映射、核心计算引擎机制及开发运维工作流。

---

## 1. 项目定位与技术栈

`poe2-knowledge-engine` 是一个面向《流放之路 2》（Path of Exile 2）的**按游戏版本隔离的强类型关系化知识库与做装概率模拟引擎**。

| 维度 | 选型与工程约定 |
| :--- | :--- |
| **运行环境** | Python `>= 3.11`，使用 `hatchling` 构建（包名：`poe2-knowledge-engine`） |
| **Web / API 框架** | `FastAPI >= 0.110` + `uvicorn[standard]` |
| **数据校验契约** | `Pydantic >= 2.6`（全链路 JSONL 序列化与 API 入参校验） |
| **数据库与迁移** | `SQLAlchemy >= 2.0`（**Core 模式**，不使用 ORM Session）+ `Alembic >= 1.13` |
| **双数据库方言兼容** | 生产/完整态使用 **PostgreSQL**（`psycopg` v3，支持原生 `ARRAY`、`GIN`、`tsvector` 全文检索）；本地开发与单测无缝降级 **SQLite**（数组自动回退为 `JSON`） |
| **抓取与解析** | `requests` + `beautifulsoup4`（带本地磁盘 HTML 快照缓存与请求限速） |
| **CLI 入口** | `pke`（映射至 `pipelines.cli:main`） |
| **代码质量与测试** | `ruff`（行宽 100，目标 `py311`）+ `pytest` / `pytest-cov` |

---

## 2. 全局目录拓扑与模块职责

```text
poe2-Knowledge-base/
├── app/                        # 在线服务层（FastAPI + 检索层 + 做装计算引擎）
│   ├── main.py                 # FastAPI 实例组装与 GET /healthz
│   ├── db.py                   # SQLAlchemy Core MetaData（23 张表定义）、跨方言类型与 Engine 管理
│   ├── api/
│   │   └── routes.py           # /v1/* REST 路由（版本、实体详情、双语检索、文档检索、词缀池与单步模拟）
│   ├── crafting/
│   │   └── engine.py           # 核心做装引擎：词缀池过滤/权重计算、装备内 Tier 重排、通货+预兆单步模拟
│   ├── domain/
│   │   ├── identifiers.py      # 实体主键生成规则（<type>:<poe2db_slug>）、属性防御原型与词缀池标签推导
│   │   └── versions.py         # 游戏版本号格式校验（如 0.5.5e）
│   ├── retrieval/
│   │   └── sql.py              # 关系表聚合查询、双语/别名模糊与排序检索、机制/补丁切片检索
│   └── providers/              # 预留扩展包（LLM / Embedding 提供方接入位，当前为空实现）
│
├── pipelines/                  # 离线数据管道层（ETL：抓取 -> 强类型契约 -> 校验 -> 幂等发布）
│   ├── cli.py                  # `pke` 命令行入口（status / collect / validate / publish）
│   ├── sources/                # 数据源适配与底层 HTTP 缓存客户端
│   │   ├── poe2db.py           # Poe2DbClient：限速请求、SHA256 计算、data/raw/ 本地 HTML/JSON 缓存
│   │   ├── constants.py        # 默认版本常量（GAME_VERSION = "0.5.5e"）与站点基础 URL
│   │   ├── common.py           # 源码文本清洗与通用 DOM 辅助函数
│   │   ├── poe2db_details.py   # 宝石/暗金详情页解析器（等级表、品质、推荐辅助等）
│   │   ├── poe2db_patch_notes.py # 补丁说明抓取并落地至 knowledge/patch_notes/
│   │   └── poe2db_*.py         # 其余按域拆分的页面抓取辅助（items / gems / aliases / mechanics / corruption）
│   ├── collectors/             # v2 领域采集器（直接产出 RelationalBundle）
│   │   ├── base_items.py       # Phase A：全类别基础装备、武器/防具数值拆解、属性原型与词缀路由标签
│   │   ├── modifiers.py        # Phase A：ModsView 词缀族、Tier 阶梯、数值区间与槽位生成权重
│   │   ├── currencies.py       # Phase A：通货、精华、预兆规则约束、符文/魂核镶嵌效果、重铸台配方
│   │   ├── build_data.py       # Phase B：技能/辅助/精魂宝石（含 1-40 级数值）、暗金装备、升华与天赋节点
│   │   └── aliases_zh.py       # 中英对照：从 poe2db zh-CN 列表页批量提取简体中文标准名与别名
│   ├── models/                 # v2 强类型数据契约（Pydantic v2，共 19 类 JSONL 表模型）
│   │   ├── __init__.py         # RelationalBundle 内存容器与 save_dir / load_dir 批量 JSONL 读写
│   │   ├── common.py           # SourceRecord, EntityRow, EntityRelationRow, AliasRecord
│   │   ├── items.py            # BaseItemRow, UniqueItemRow, UniqueItemModRow
│   │   ├── modifiers.py        # ModGroupRow, ModTierRow, ModTierStatRow, ModSpawnWeightRow
│   │   ├── crafting.py         # CurrencyRow, SocketableEffectRow, CraftingRecipeRow, CraftingRecipeInputRow
│   │   └── build_data.py       # GemRow, GemLevelRow, AscendancyClassRow, PassiveNodeRow
│   ├── publish/                # 入库与版本发布编排
│   │   ├── publish.py          # 发布主流程：加载 Bundle -> 引用完整性校验 -> 导表 -> 导文档 -> 激活版本
│   │   ├── ingest_relational.py# SQLAlchemy 批量幂等 Upsert（兼容 PG / SQLite，BATCH_SIZE=500）与切版逻辑
│   │   └── documents.py        # 扫描 knowledge/ 下 Markdown，按标题切片写入 document / document_chunk
│   ├── normalize/              # [v1 遗留] 旧版宽表去重逻辑（v2 已由 collectors + ingest_relational 接管）
│   └── validate/               # [v1 遗留] 旧版宽表字典校验（v2 已由 Pydantic + publish.validate_bundle 接管）
│
├── migrations/                 # Alembic 数据库结构迁移
│   ├── env.py                  # 绑定 app.db.metadata 与动态 DATABASE_URL
│   └── versions/
│       ├── 0001_initial.py     # v1 初始表结构
│       └── 0002_relational_domain_schema.py # v2 迁移：移除 entity_revision，建齐强类型表及 PG GIN/FTS 索引
│
├── knowledge/                  # 纳入 Git 版本控制的非结构化知识文本（Markdown）
│   ├── mechanics/              # 游戏机制词条说明（如 armour.md,ignite.md, stun.md 等 30 篇）
│   └── patch_notes/            # 游戏版本更新日志（如 0.5.5e.md）
│
├── data/                       # 本地运行态产物目录（已配置 .gitignore，不入 Git）
│   ├── raw/                    # 网页原始快照：<slug>.html 与元数据 <slug>.json（含抓取时间与 sha256）
│   └── normalized/v2/          # 规范化强类型数据表：19 个与 RelationalBundle 对应的 *.jsonl 文件
│
├── docs/                       # 工程架构、Schema 设计与数据覆盖审计文档
├── evals/                      # 问答与检索评测集（seed_questions.jsonl）
├── schemas/                    # [v1 遗留] 早期 JSON Schema 定义文件，v2 以 pipelines/models/ 为唯一契约权威
└── tests/                      # 单元与端到端集成测试（基于内存/临时 SQLite 实跑全链路 SQL）
```

> **维护注意（v1 历史遗留文件识别）**：
> 仓库经历过从“v1 `entity_revision` JSONB 宽表”到“v2 全关系化强类型表”的架构升级。以下模块属于 v1 兼容/历史残留，**不再参与 v2 主流程**（`pke` 与 `/v1/*` API 均不依赖它们）：
> - `schemas/*.json`
> - `pipelines/normalize/normalize.py`
> - `pipelines/validate/validate.py`
> - `pipelines/publish/ingest.py` 与 `pipelines/publish/enrich.py`

---

## 3. 端到端数据流架构

```mermaid
flowchart LR
    subgraph Source["1. 外部源与本地快照"]
        WEB["poe2db.tw (us / cn)"]
        RAW["data/raw/*.html + *.json"]
        MD["knowledge/**/*.md"]
        WEB -- "Poe2DbClient 限速抓取" --> RAW
    end

    subgraph Pipeline["2. 离线管道 (pipelines / pke)"]
        COL["collectors/*\n(Phase A / Phase B / Aliases)"]
        JSONL["data/normalized/v2/*.jsonl\n(19 类 Pydantic 模型)"]
        VAL["publish.validate_bundle\n(外键与源引用校验)"]
        ING["ingest_relational + documents\n(500行分批幂等 Upsert)"]
        RAW --> COL --> JSONL --> VAL --> ING
        MD --> ING
    end

    subgraph Storage["3. 关系数据库 (PostgreSQL / SQLite)"]
        DB[("23 张强类型表\n+ release_state 单行切版指针")]
        ING -- "原子激活版本" --> DB
    end

    subgraph Serving["4. 在线服务 (app / FastAPI)"]
        RET["retrieval/sql.py\n实体聚合 / 双语搜索 / FTS"]
        CRAFT["crafting/engine.py\n词缀池权重 / 通货预兆模拟"]
        API["api/routes.py\nREST /v1/*"]
        DB --> RET & CRAFT --> API
    end
```

### 版本隔离与零停机切版机制
1. 除全局实体目录表 `entity` 与数据源登记表 `source` 外，**所有业务数据表均将 `game_version` 作为联合主键的一部分**。
2. 新版本数据通过 `pke publish --version <ver>` 幂等写入后，默认状态为 `draft` 或 `published`，不会影响线上正在服务的旧版本查询。
3. 当传入 `--activate` 时，`activate_release()` 在同一事务内将目标版本标记为 `published`（旧版置为 `superseded`），并更新单行指针表 `release_state(id=1).current_game_version`。
4. 所有 API 接口均支持可选查询参数 `?version=0.5.5e`；未传时自动读取 `release_state` 当前激活版本。

---

## 4. 数据库 23 张表全景映射（`app/db.py`）

代码中 `app.db.metadata` 共定义了 **23 张表**，分为三大模块。跨方言兼容类型通过 `with_variant` 实现：`TextArray` / `FloatArray` 在 PostgreSQL 下使用原生 `ARRAY`（配合 `GIN` 索引），在 SQLite 下自动映射为 `JSON`。

### 4.1 模块一：目录主干、版本溯源与文档切片（8 张）

| 表名 | 主键 / 核心唯一约束 | 作用说明 | 对应 JSONL（`data/normalized/v2/`） |
| :--- | :--- | :--- | :--- |
| `release` | `PK(id)`, `UQ(game_version)` | 游戏版本注册表（版本号、赛季名、状态、发布时间） | 发布时由参数生成 |
| `release_state` | `PK(id=1)` | 单行指针表，`current_game_version` 指向当前默认激活版本 | `activate_release` 维护 |
| `source` | `PK(id)` | 抓取溯源表（`source:<sha256>`、原始 URL、抓取时间、内容哈希） | `sources.jsonl` |
| `entity` | `PK(id)` | 全局实体主目录（跨版本共享）：`id`、`type`、`poe2db_slug`、英文名、`name_zh`、`aliases[]`、`icon_url` | `entities.jsonl` + `aliases.jsonl` |
| `entity_relation` | `PK(id)`, `UQ(game_version, from_id, rel_type, to_id)` | 跨实体有向关系边（如 `grants_skill`、`recommended_support`、`belongs_to_ascendancy`、`cultivated_variant_of`） | `relations.jsonl` |
| `evidence` | `PK(id)` | 行级事实原文引用溯源表（预留高优争议事实核查） | 按需写入 |
| `document` | `PK(id)` | `knowledge/` 下机制与补丁 Markdown 文档元信息与 SHA256 | `documents.py` 扫描入库 |
| `document_chunk` | `PK(id)` | Markdown 按标题切分后的检索片段（PG 下建有英文 `tsvector` GIN 索引） | `documents.py` 切分入库 |

### 4.2 模块二（Phase A）：装备、词缀池与做装规则（11 张）

| 表名 | 主键 | 作用说明 | 对应 JSONL |
| :--- | :--- | :--- | :--- |
| `base_item_revision` | `(entity_id, game_version)` | 基础装备面板（攻击/暴击/攻速/护甲/闪避/护盾/精魂/需求）、属性防御原型 `attr_archetype`、词缀匹配标签链 `mod_pool_tags[]` | `base_items.jsonl` |
| `unique_item_revision` | `(entity_id, game_version)` | 暗金装备主表（关联基底、腐化培育变体标记 `is_cultivated`、掉落来源、背景文本） | `unique_items.jsonl` |
| `unique_item_mod` | `(entity_id, game_version, mod_kind, ord)` | 暗金装备词缀明细（隐式/显式/腐化/符文锻造、数值范围 `min_val_1..max_val_2`、机制关键字引用） | `unique_item_mods.jsonl` |
| `mod_group` | `(group_id, game_version)` | 词缀族（所属域 `domain`、前后缀类型 `affix_type`、互斥族 `exclusion_family`、词缀标签 `mod_tags[]`） | `mod_groups.jsonl` |
| `mod_tier` | `(mod_id, game_version)` | 具体词缀阶梯（所属 `group_id`、词缀名、全局阶梯号、需求物等 `req_ilvl`） | `mod_tiers.jsonl` |
| `mod_tier_stat` | `(mod_id, game_version, ord)` | 单个词缀阶梯下的多行属性数值模板与上下限区间 | `mod_tier_stats.jsonl` |
| `mod_spawn_weight` | `(mod_id, game_version, target_tag)` | 词缀在特定目标标签（如 `wand`, `str_int_armour`, `default`）上的生成权重（`weight >= 0`） | `mod_spawn_weights.jsonl` |
| `currency_revision` | `(entity_id, game_version)` | 通货/精华/预兆/符文/催化剂属性与做装规则列（`min_mod_ilvl`、`forced_mod_tags[]`、`omen_affix_scope`、`omen_roll_rule`） | `currencies.jsonl` |
| `socketable_effect` | `(entity_id, game_version, effect_kind, slot_target, ord)` | 符文/魂核/精华镶嵌在不同部位（武器/防具/法器等）的具体词缀效果 | `socketable_effects.jsonl` |
| `crafting_recipe` | `(recipe_id, game_version)` | 重铸台/符文锻造/涂油配方主表 | `crafting_recipes.jsonl` |
| `crafting_recipe_input` | `(recipe_id, game_version, ord)` | 配方的输入材料明细与数量 | `crafting_recipe_inputs.jsonl` |

### 4.3 模块三（Phase B）：宝石、升华与天赋（4 张）

| 表名 | 主键 | 作用说明 | 对应 JSONL |
| :--- | :--- | :--- | :--- |
| `gem_revision` | `(entity_id, game_version)` | 技能/辅助/精魂/授予技能宝石基础属性（`gem_kind`、`is_meta`、`is_lineage`、标签、描述、品质效果） | `gems.jsonl` |
| `gem_level` | `(entity_id, game_version, level)` | 宝石 1–40 级逐级精确数值（需求等级/属性、蓝耗/精魂、冷却、伤害效用、每级数值数组） | `gem_levels.jsonl` |
| `ascendancy_class` | `(entity_id, game_version)` | 升华职业归属基础职业与简介 | `ascendancies.jsonl` |
| `passive_node` | `(entity_id, game_version)` | 核心天赋（Keystone）、大点（Notable）、升华天赋、永恒珠宝天赋及涂油情绪配方 `anoint_emotion_ids[]` | `passives.jsonl` |

---

## 5. 核心业务子系统实现细节

### 5.1 实体主键与词缀池标签推导（`app/domain/identifiers.py`）
- **统一实体 ID 规范**：凡在 `poe2db` 有独立详情页的实体，ID 统一采用 `<entity_type>:<poe2db_slug>`（如 `/us/Expert_Dualstring_Bow` 转为 `base_item:expert_dualstring_bow`）。宝石统一使用前缀 `gem:`（检索层 `sql.py` 同时向下兼容 `skill_gem:` / `support_gem:` / `spirit_gem:` 旧前缀自动转换）。
- **防具属性原型推导（`derive_attr_archetype`）**：根据力量/敏捷/智慧需求自动推导 `str`、`dex_int`、`str_dex_int` 等原型。
- **有序词缀路由标签链（`derive_mod_pool_tags`）**：将 `item_class` 与 `attr_archetype` 映射为按优先级排列的标签列表。例如力智胸甲推导为 `['body_armour', 'str_int_body_armour', 'str_int_armour', 'armour', 'default']`。

### 5.2 词缀池计算与单步做装模拟引擎（`app/crafting/engine.py`）
1. **权重优先级短路匹配（`query_mod_pool`）**：
   - 对每个候选词缀 `mod_id`，按装备 `mod_pool_tags` 从具体到宽泛依次查找 `mod_spawn_weight`。
   - **关键机制**：一旦命中排在前面的专属标签（即使其 `weight == 0` 表示显式禁用该基底），立即采用该权重并停止匹配后续 `default` 等宽泛标签，严格还原游戏内生成表逻辑。
   - **过滤与装备内 Tier 重排**：过滤 `min_mod_ilvl <= req_ilvl <= ilvl` 且排除已占用的 `mod_group` 与 `exclusion_family`；对同一词缀族在该基底上可出的所有阶梯按 `req_ilvl` 降序重排计算装备内 `tier_rank`（`1` 即该基底上的真 T1）及 `t1_req_ilvl` 门槛。
2. **通货 + 预兆组合模拟（`simulate_crafting_step`）**：
   - **通货下限过滤**：读取 `currency_revision.min_mod_ilvl`（如高阶/完美崇高或混沌宝珠自动截断低物等词缀；若库中未录入该通货，内置按 slug 关键字的回退推导规则）。
   - **预兆修饰器叠加**：
     - 左旋/右旋预兆（`omen_affix_scope = prefix | suffix`）：锁定只抽前缀或后缀池。
     - 同质化预兆（`omen_roll_rule = matching_tags`）：提取装备现有词缀标签集合并入 `required_pool_tags`，仅保留带同类标签的候选词缀。
     - 削切预兆（`omen_roll_rule = lowest_ilvl`）：定位当前装备（或指定前后缀范围内）`req_ilvl` 最低的已有词缀作为移除目标；若配合混沌石使用，被移除词缀所属的互斥组将重新释放回候选池。
     - 双倍动作预兆（`omen_roll_rule = double_action`）：`roll_count = 2`，目标标签综合命中率按 $P = 1 - (1 - p)^2$ 计算。
   - **瓦尔宝珠腐化**：识别 `vaal` 通货并自动切换词缀池至 `corrupted_implicit`。

### 5.3 关系聚合与检索层（`app/retrieval/sql.py`）
- **实体全量详情（`get_entity`）**：一次请求聚合 `entity` 主表、对应领域子表（如 `gem_revision` + 全部 `gem_level`、或 `currency_revision` + `socketable_effect`）、正向与反向 `entity_relation` 关联边，以及 `source` 抓取溯源信息。
- **双语与别名排序检索（`search_entities`）**：同时匹配英文标准名、中文标准名 `name_zh`、`poe2db_slug` 与 `aliases` 数组；按“精确匹配 (rank 0) → 前缀匹配 (rank 1) → 子串包含 (rank 2)”优先级排序返回。
- **机制与补丁文档检索（`search_documents`）**：在 PostgreSQL 下优先走 `plainto_tsquery` 全文索引并回退 `ILIKE`；在 SQLite 下自动使用大小写不敏感子串匹配。

---

## 6. 开发、运维与测试工作流

### 6.1 环境初始化
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

### 6.2 数据库配置（SQLite 快速开发 vs PostgreSQL 生产态）
- **本地零依赖开发（SQLite）**：
  ```powershell
  $env:DATABASE_URL = "sqlite:///data/poe2.sqlite3"
  # 首次发布加 --init-db 自动建齐 23 张表
  pke publish --version 0.5.5e --league "Runes of Aldur" --init-db --activate
  ```
- **PostgreSQL 标准环境**：
  复制 `.env.example` 配置连接串（默认 `postgresql+psycopg://poe2_rw:poe2_rw_dev@127.0.0.1:5432/poe2`），执行迁移：
  ```powershell
  alembic upgrade head
  ```

### 6.3 `pke` 数据管道常用命令
```powershell
# 查看管道状态
pke status

# 采集 Phase A（基底 + 词缀池 + 通货/精华/预兆/符文/配方）及中文别名
pke collect poe2db --phase A --include-aliases

# 全量采集（Phase A + Phase B 宝石/暗金/升华/天赋 + 详情页逐级数值）
pke collect poe2db --phase all --include-aliases --fetch-details

# 离线校验 data/normalized/v2/*.jsonl 的 Pydantic 类型与跨表外键引用
pke validate

# 批量幂等导入数据库 + 导入 knowledge/ Markdown 文档 + 原子切换当前激活版本
pke publish --version 0.5.5e --league "Runes of Aldur" --activate
```

### 6.4 启动 API 与执行验证
```powershell
# 启动在线 API 服务（默认 http://127.0.0.1:8000，交互式文档见 /docs）
uvicorn app.main:app --reload

# 运行全部单元与 SQLite 端到端集成测试
pytest

# 运行代码静态检查与格式校验
ruff check .
```

### 6.5 测试矩阵说明（`tests/`）
| 测试文件 | 覆盖范围 |
| :--- | :--- |
| `test_relational_and_crafting.py` | **核心集成测试**：23 张表建表、Bundle 幂等重复导入、实体详情聚合、双语搜索、词缀池权重优先级短路、通货/预兆组合模拟 API 全链路验证 |
| `test_api_routes.py` / `test_health.py` | FastAPI 路由可用性与 `/healthz` 健康检查 |
| `test_identifiers.py` / `test_versions.py` | Slug 提取、属性原型与词缀标签推导、版本号校验 |
| `test_parsers.py` / `test_details.py` | HTML 列表页与宝石/暗金详情页 DOM 解析器单测 |
| `test_pipeline.py` | 数据管道基础处理逻辑回归测试 |

---

## 7. 常见扩展指南

1. **新增一类可检索实体或业务字段**：
   - 在 `pipelines/models/` 对应模块补充 Pydantic 行字段 → 在 `app/db.py` 对应 `Table` 增加列并生成 Alembic 迁移脚本 → 更新 `pipelines/collectors/` 解析逻辑 → 在 `pipelines/publish/ingest_relational.py` 的 `update_cols` 中登记新列 → 在 `app/retrieval/sql.py` 的 `_load_domain_detail` 暴露返回。
2. **新增新的预兆或通货做装机制**：
   - 在 `pipelines/collectors/currencies.py` 解析出对应的规则枚举写入 `CurrencyRow` → 在 `app/crafting/engine.py` 的 `simulate_crafting_step()` 中补充候选池过滤或概率组合公式 → 在 `tests/test_relational_and_crafting.py` 添加确定性断言用例。
3. **补充游戏机制词条或新版本补丁说明**：
   - 直接在 `knowledge/mechanics/` 或 `knowledge/patch_notes/` 下新增 `.md` 文件（带 `# 标题` 及二级子标题便于切片），重新运行 `pke publish --version <ver>` 即可幂等更新文档检索库。
