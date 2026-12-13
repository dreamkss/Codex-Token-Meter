# 刻度 · Codex 用量

统计本机 Codex 用了多少 token，按模型估算 API 等价费用。支持实时侧栏、离线看板和 CSV 导出。无需 API 密钥。

[下载最新版](https://github.com/dreamkss/Codex-Token-Meter/releases/latest) 并解压，保留隐藏目录 `.agents`。在项目目录运行 `sh ./安装插件.sh` 安装插件。只想看一次统计时，运行 `sh ./刷新看板.sh` 即可生成离线报告。需要 Python 3.10+，推荐 3.14。

![刻度用量看板，使用模拟数据](docs/dashboard.png)

*上图使用模拟日志生成。*

## 打开侧栏

在 Codex 中说 **「打开刻度侧栏」**，或者选择「刻度 · Codex 用量」的侧栏提示。实时面板在 Codex 内置浏览器右侧打开，显示今天、近 7 天、本月和累计的 token 与 API 等价金额。「完整看板」和「紧凑侧栏」可以互相切换。插件不改变左侧会话列表。

实时面板在可见时每分钟自动更新。「立即刷新」会重新扫描本机日志并更新数字，保留所选时间和筛选条件。刷新期间可以继续查看旧数据。服务闲置 30 分钟自动退出，之后再说「打开刻度侧栏」即可。离线文件的「重读快照」只读取磁盘上已生成的报告。

## 在 Codex 里用

- 「用 $codex-usage 刷新用量看板，告诉我今天花了多少 token。」
- 「用 $codex-usage 比较近 7 天每个项目的输入、缓存命中和输出。」
- 「用 $codex-usage 看这个会话花了多少 token，单独列出子代理和自动审查。」
- 「打开刻度完整看板，看看我的 API 等价费用。」

也可以运行 `sh ./打开侧栏.sh` 取得当前实时侧栏的临时本机地址。加 `--view dashboard` 获取完整看板地址。运行 `sh ./刷新看板.sh` 会重建 `本机报告/用量侧栏.html` 和 `本机报告/用量看板.html` 两个离线文件。侧栏始终显示本机全部来源。完整看板默认展示近 7 天，可筛选项目、模型和来源。顶部四张卡片可切换时段，今天按小时显示，其他日期按天或多天分组。选择「自选日期」可指定任意历史区间。CSV 导出包含当前筛选结果、等价金额、未计价用量和价格表日期。

### 后台更新

如需在关闭面板后继续更新，可以在 Codex 中说「每小时运行这个项目的 `刷新看板.sh --quiet`，只在失败时通知我」。可在 Codex 的定时任务中修改周期或暂停。定时任务由 Codex 执行，可能产生模型用量，统计会计入本机日志中记录的这些用量。实时面板的自动和手动刷新只用本机 Python。安装包不会自动创建后台任务。

## 如何理解 API 等价估算

按 2026-12-13 核对的 [OpenAI Standard API 价格](https://developers.openai.com/api/docs/pricing/)统一重算各时段。金额只覆盖有可靠报价和输入输出分项的记录。未匹配的模型或别名、自动审查等保留在总用量中，在价格旁单列未计价 token。全未计价时显示「暂无报价」，JSON 中为 null，CSV 留空。**金额用于比较，不代表实际账单、按历史日期结算的费用或订阅消耗。**

| 模型 | 普通输入 | 缓存命中 | 30 分钟写入 | 输出 |
| --- | ---: | ---: | ---: | ---: |
| [GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra)、[GPT-6.2 Astra](https://developers.openai.com/api/docs/models/gpt-6.2-astra) | 8 | 0.4 | 10 | 40 |
| [GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol)、[GPT-6.1 Sol](https://developers.openai.com/api/docs/models/gpt-6.1-sol) | 2 | 0.1 | 2.5 | 10 |
| [GPT-6.1 Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra) | 1 | 0.05 | 1.25 | 5 |
| [GPT-6 Astra](https://developers.openai.com/api/docs/models/gpt-6-astra) | 10 | 1 | 12.5 | 50 |
| [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) | 0.1 | 0.01 | 0.125 | 0.5 |
| [GPT-5.6 Terra](https://developers.openai.com/api/docs/models/gpt-5.6-terra) | 2 | 0.2 | 2.5 | 12 |

表格单位为美元 / 百万 tokens。普通输入从输入中扣除缓存命中和写入，输出包含推理。按每条去重后的用量增量计算，再汇总为天、模型或项目。单次输入严格超过 272,000 时，整次输入和缓存费用乘 2，输出乘 1.5。若一个增量合并了多次请求，阈值计算可能偏高。无法确认保留时长的缓存写入按 30 分钟估算。不含工具调用费用、加速档、长时间缓存保留、地区溢价和折扣。刷新更新用量，价格表随插件版本发布，维护位置为 `scripts/pricing.py`。

## 如何理解用量

- 总量取自本机 Codex 写入的用量事件。正常情况下等于输入加输出。输入包含缓存命中，输出包含推理。扣除缓存输入后的数值等于总量减去缓存输入。各字段可对照 [Codex 的 TokenUsage 定义](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/protocol.rs)。
- 默认计入主会话、子代理与自动审查。可以按来源筛选。会话按根会话短号合并，线程保留独立短号。项目按工作目录短名分组，遇到同名目录时追加短标识。共享同一设备和数据目录的账户会被汇总。
- 读取 `CODEX_HOME` 下的 `sessions` 和 `archived_sessions`，没有配置时使用 `~/.codex`。只统计有用量事件的普通及 Zstandard 压缩日志。按事件时间归入当地日期。相同线程副本取记录最完整的一份，用累计增量排除重复上报，按继承边界跳过分支中的历史前缀。没有累计值时尝试取单次增量。历史缺失、计数重置、没有继承标记的旧格式和未写入磁盘的数据可能影响结果。
- **这份统计不能推算账单、套餐积分或剩余额度。** 其他设备和云端任务只有写入本地记录后才会计入。

## 安装与命令行

解压到可以长期保留的本地目录，保持隐藏目录 `.agents` 完整，执行 `sh ./安装插件.sh`。脚本使用 Codex CLI 注册 `meter-local` 和 `codex-token-meter`。安装使用 [Codex 插件目录结构](https://developers.openai.com/plugins/build/plugins)。需要支持本地插件的 Codex 和 Python 3.10+。建议 Python 3.14，旧版 Python 需要本机提供 `zstd` 命令才能读取压缩历史。

```bash
sh ./刷新看板.sh --period today --group source
sh ./刷新看板.sh --period 30d --group model --source work
python3 -B plugins/codex-token-meter/skills/codex-usage/scripts/usage.py --period month --format json
python3 -B plugins/codex-token-meter/skills/codex-usage/scripts/usage.py --help
```

本机以纽约时区为准。其他时区可以添加 `--tz Asia/Shanghai` 等 IANA 时区名。两个日期端点均包含在内。命令行默认最多显示 10 组，所有分组用 `--limit 0`。

## 数据边界

离线扫描不联网，实时面板按需在 127.0.0.1 随机端口启动临时服务。仅提供两个指定页面、状态检查和固定的重新统计操作。刷新会校验本机地址、页面来源、随机访问路径与专用请求头。无需读取凭证，不修改源日志。报告和可选索引包含统计时间、模型、工作目录短名、会话与线程短号、来源及用量元数据，不保存会话标题、消息或工具输出。完整看板内含所有日期的数据，即使当前只显示今天。请勿分享临时面板地址、索引或报告目录。侧栏只嵌入分时汇总和时段统计。如需隐去项目和会话名，直接以 `--anonymous` 运行 Python 命令，不带索引和项目、会话筛选。索引可重新生成。

卸载时先在 Codex 停用相关定时任务，关闭实时面板，再依次执行 `codex plugin remove codex-token-meter@meter-local` 和 `codex plugin marketplace remove meter-local`。这会保留已生成的本机报告。

## 测试

`python3 -B -m unittest discover -s tests` 使用临时合成数据。安装 Playwright 和 Chromium 后，运行 `node tests/panel.cjs` 验证临时服务、定时与手动刷新，以及筛选保持。用 `sh ./刷新看板.sh` 生成默认报告后，运行 `node tests/dashboard.cjs 本机报告/用量看板.html 本机报告` 可测试时段、筛选、导出与布局，并在第二个目录保存含本机统计数字的测试截图。
