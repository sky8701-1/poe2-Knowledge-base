# 数据采集说明与已知缺口

> 版本：0.5.5e ｜ 采集时间：2026-11-24 ｜ 源：poe2db.tw（限速抓取，只存规范化事实与来源链接）

## 覆盖

| 类别 | 数量 | 来源页 |
| --- | --- | --- |
| 技能宝石 skill_gem | 185 | /us/Skill_Gems |
| 辅助宝石 support_gem | 598 | /us/Support_Gems |
| 精魂宝石 spirit_gem | 33 | /us/Spirit_Gems |
| 独特装备 unique_item | 434 | /us/Unique_item |
| 基础装备 base_item | 1732 | 31 个装备分类页 |
| 补丁说明 | 1 | /us/Version_0.5.5e → knowledge/patch_notes/0.5.5e.md |

## 已知缺口（记录，不当作空值事实）

1. **68 个辅助宝石在列表页无等级/标签**（如 Ruthless、Unbreakable、Prolonged Duration III）。列表页不渲染其 `(N)` 等级与 `gem_tags`，需后续从详情页补全。
2. **138 个基础装备无基础防御属性**（`properties` 为空）——珠宝/药水/护符等槽位本无护甲/闪避/护盾，属正常。
3. **19 个基础装备跨分类重名**（同名基础类型出现在多个分类页），阶段 2 normalize 需做跨页去重与冲突标记。
4. 独特装备仅采集了名称与基础类型，**未采集其显式词缀/数值**（需详情页补全，阶段 2+）。
5. 技能宝石仅采集列表页字段（颜色/等级/标签/URL），**描述、伤害、蓝耗等详情待阶段 2+ 详情页采集**。

## 幂等与可重复

- 每次抓取按 URL 存 `data/raw/*.html` + 元数据（`content_hash = sha256`，`retrieved_at`）。
- 相同 URL 重复抓取命中磁盘缓存，`content_hash` 稳定；导入幂等性在阶段 2 校验。
- 补丁页 `/us/Version_1.0.0` 已存在但未发布，发布前需人工确认是否为占位页。
