# poe2-knowledge-engine

PoE2 基础知识库 v1：能按游戏版本查询、能追溯来源、能持续更新的结构化实体库 + 机制文档检索 + 带出处问答 API。

## 目标版本

首个发布版本：**0.5.5e**（league: Runes of Aldur v0.5）。数据源：poe2db.tw（限速抓取，只存规范化事实与来源链接）。

## 分层

- **原始层**：`data/raw/`（不入 Git）——页面快照 + 抓取时间 + 内容哈希
- **规范层**：`schemas/` JSON Schema；`knowledge/` 机制与补丁 Markdown
- **服务层**：PostgreSQL 实体/来源/版本表；文档切片（FTS 检索，向量检索可插拔）
- **应用层**：FastAPI 查询/问答 API；`pke` 命令行管道

## 目录

```
app/            # FastAPI：api / domain / retrieval / providers
pipelines/      # 采集(sources) / 规范化(normalize) / 校验(validate) / 发布(publish)
schemas/        # JSON Schema 数据契约
migrations/     # Alembic 数据库迁移
knowledge/      # mechanics / patch_notes 的 Markdown
evals/          # 人工核对评测集与指标
docs/           # 架构与操作手册
tests/          # 关键测试
data/           # raw / normalized（不入 Git）
```

## 快速开始

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"

# 起空服务（阶段 0 验收）
uvicorn app.main:app --reload
curl http://127.0.0.1:8000/healthz
```

## 权威顺序

游戏原始数据/官方公告优先；第三方数据库补充与交叉核对；社区攻略仅作带作者与日期的观点。来源优先级不代替逐条校验。
