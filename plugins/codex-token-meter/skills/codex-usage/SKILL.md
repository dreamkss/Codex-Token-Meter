---
name: codex-usage
description: 当用户要打开刻度侧栏、查看或刷新 Codex 用量看板、查询今天或历史 token 用量、API 等价价格、缓存或推理占比，或按项目、模型、会话统计时使用。使用本机日志。实际 API 账单、剩余限额或任意文本长度另查。
---

# 刻度 · Codex 用量

## 在 Codex 中打开

- 用户要打开插件、侧栏或实时看板时，直接用本技能的绝对路径运行 `python3 -B scripts/panel.py --dir <报告目录> --view sidebar --tz America/New_York`。用户指定完整看板时改用 `--view dashboard`。报告目录优先使用本地插件源所在的 Codex-Token-Meter/本机报告，可用 `codex plugin list --marketplace meter-local --json` 获取该插件的 marketplaceSource.source。没有对应的本地源时使用当前工作目录的 本机报告。时区按用户要求调整。
- 只使用命令实际返回的 127.0.0.1 地址，调用桌面工具 `open_in_codex`，参数 `placement` 为 `right`，`target` 为 `{"type":"browser","url":"命令返回的完整地址"}`。不需要外部浏览器。地址只用于当前用户的本机预览，不转发给别人。服务按需启动，30 分钟无访问后退出。已失效时重新运行命令。若本机无法启动面板，生成离线报告并说明手动刷新仅在实时面板中重新统计。
- 实时面板可见时每分钟重算，点击「立即刷新」立即重算。用户明确要求配置后台定时更新时，检查现有任务，使用 Codex 的 automation_update 安排运行本地插件源的 `刷新看板.sh --quiet`。只打开面板无需创建定时任务。

## 查询用量

每次查询数字都运行本目录下的 `scripts/usage.py`，通过绝对路径调用。优先使用 Python 3.14，可解压 Zstandard 历史记录。统计无需访问外网。不要从旧看板复制答案。

- 先回复用户所问时间段实际花费的完整 token 数字。需要时补充输入（包含缓存）、输出（包含推理）、扣除缓存输入后的量。避免把子项重复相加。说明统计截止时间和时区。若未指定时段，列出今天、近 7 天、本月和累计。
- 按用户所在时区传入 `--tz`，例如 `America/New_York`。起止日期均包含。默认涵盖主会话、子代理与自动审查。查询单个会话时可用 `--session` 加根会话 ID。按项目选择工作目录短名。当输出包含缺失或损坏提示，明示范围。只在需要时报告项目名，勿披露用户对话、完整路径或标识。
- 金额取 JSON 中的 `api_usd`，为已定价部分的标准 API 等价估算，单位美元。提供 `unpriced_tokens`，若金额为 null 说明缺少对应价格，不能当作零元。价格按 `price_date` 的本地费率表统一计算，不能据此推算实际账单、积分或套餐余额。
- 需要更新离线报告时，使用插件源的 `刷新看板.sh`，或同时传入 `--html 本机报告/用量看板.html --sidebar 本机报告/用量侧栏.html --cache 本机报告/usage.cache`。文件名已被其他内容占用时改用新的路径。需要链接时返回对应报告的绝对路径 Markdown 链接。
- 看板可切换所有日期，包含本机完整历史的分组汇总。仅需要指定区间数据时，用终端汇总或导出 CSV。向他人提供报告前提醒用户包含用量信息，按需使用 `--anonymous` 隐去目录短名与会话短号。该模式不可与 `--cache`、`--session`、`--project` 同时使用。

```bash
python3 -B scripts/usage.py --period today --group source --format json
python3 -B scripts/usage.py --period 7d --tz America/New_York --cache 本机报告/usage.cache --html 本机报告/用量看板.html
python3 -B scripts/usage.py --period month --group project --limit 0
python3 -B scripts/usage.py --from 2026-12-01 --to 2026-12-07 --group day --limit 0 --format csv
python3 -B scripts/usage.py --help
```

`--source work` 排除自动审查，`primary` 只看主会话，`agent` 只看子代理，`review` 只看自动审查。会话按根会话合并，线程逐个计算。CSV 默认显示前 10 组，`--limit 0` 输出所有组。
