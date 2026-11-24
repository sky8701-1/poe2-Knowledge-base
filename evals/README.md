# 评测集说明

种子问题集用于阶段 5 回归评测。字段：

- `id`：稳定编号
- `q`：问题文本（en / zh）
- `lang`：`en` | `zh`
- `q_type`：`skill` | `equipment` | `mechanics` | `version` | `no_answer`
- `expected`：人工核对的期望答案（用于判定正确/错误/不确定）
- `expected_entity`：期望命中的实体 ID（可空）
- `version`：目标游戏版本

指标：精确查询命中率、Recall@K、引用正确率、版本串用次数、拒答正确率。基线形成后定阈值，不预设百分比。

中文名称类问题依赖阶段 2/3 的别名层；`no_answer` 类期望系统拒答且给出 uncertainties。
