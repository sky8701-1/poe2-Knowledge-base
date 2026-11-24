# 冲突判定（19 条同名基础装备跨分类重复）

> 判定时间：2026-11-24 ｜ 结论：17 条判定为「Belt」正确，2 条维持冲突待人工复核。

## 背景

采集时同一基础装备出现在多个 poe2db 分类页（如 Belts 与 Charms），去重时保留首个分类并标记 `conflict`。

## 判定结果

### 已判定（17 条）：保留「Belt」，清除 conflict

poe2db 的 `Charms` 页把腰带基础类型也列了一遍，属交叉引用错误。这些实体的正确分类是 **Belt**：

Double Belt、Fine Belt、Forking Belt、Golden Obi、Heavy Belt、Invoking Belt、Linen Belt、Long Belt、Mail Belt、Ornate Belt、Plate Belt、Rawhide Belt、Runemastered Heavy Belt、Sinew Belt、Stalking Belt、Utility Belt、Wide Belt。

处理：`verification_status` 由 `conflict` 改为 `pending`（分类已判定，仍待人工核验数值）。

### 维持 conflict（2 条）：待人工复核

| 实体 | 出现的分类 | 保留分类 | 说明 |
| --- | --- | --- | --- |
| Energy Blade | One Hand Sword / Two Hand Sword | One Hand Sword | 技能生成的武器，单手/双手归属存疑 |
| Runemastered Venerable Defender | Shield / Buckler | Shield | 圆盾是盾牌子类，具体归类存疑 |

处理：保持 `verification_status = conflict`，不强行判定。
