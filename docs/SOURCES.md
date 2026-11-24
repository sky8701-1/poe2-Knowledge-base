# 来源台账（Source Ledger）

> 逐来源核对使用条款与限制；Git 只存规范化事实与来源链接，不分发整站快照。
> 核对时间：2026-11-24

## A 级（v1 主源）

| 来源 | URL | 类别 | 用途 | 许可/条款 | 限制 | 最后核对 |
| --- | --- | --- | --- | --- | --- | --- |
| poe2db.tw（技能/装备/词缀/独特） | https://poe2db.tw/us/ | thirdparty | 技能、装备基底、词缀、独特装备的结构化事实 | 社区 Wiki 类站点；限速抓取、只存规范化事实与来源链接 | ≥1s/请求；解析结构变更需显式报错 | 2026-11-24 |
| poe2db.tw 补丁页 | https://poe2db.tw/us/Version_0.5.5e | thirdparty | 补丁说明 Markdown | 同上 | 保留来源 URL 与抓取时间 | 2026-11-24 |

## B 级（交叉核对，不发布）

| 来源 | URL | 说明 |
| --- | --- | --- |
| LocalIdentity/poe2-data | https://github.com/LocalIdentity/poe2-data | 上次推送 2025-01-21、无 LICENSE；仅字段交叉核对 |

## C 级（用户侧可选）

| 来源 | URL | 说明 |
| --- | --- | --- |
| rajtik76/poe2-toolkit | https://github.com/rajtik76/poe2-toolkit | MIT；GGPK 提取需游戏客户端，作用户侧可选导出 |

## 受限

| 来源 | URL | 说明 |
| --- | --- | --- |
| pathofexile.com 官方 | https://www.pathofexile.com/ | 本机 403（Cloudflare）；官方 URL 仅作引用，抓取走 poe2db 镜像页 |

## 备注

- 当前版本由 poe2db 首页 league 标识确认：Runes of Aldur v0.5，补丁链 0.5.5 … 0.5.5e。
- `Version_1.0.0` 页已存在，发布前需人工确认是否为占位页。
