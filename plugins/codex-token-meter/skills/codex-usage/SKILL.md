---
name: codex-usage
description: 当用户要打开刻度、独立用量窗口、查看模型表现、检查推理档位变化、运行刻度自测、查看或刷新 Codex 用量看板、查询今天或历史 token 用量、API 等价价格、缓存或推理占比，或按项目、模型、会话统计时使用。使用本机日志。实际 API 账单、剩余限额或任意文本长度另查。
---

# 刻度 · Codex 用量

## 打开刻度

- 用户说「打开刻度」、「打开用量插件」或「在 GPT 里查看用量」时，优先打开 GPT 主区域内的刻度页。只有在用户已经安装并启用本地导航适配器的 Linux 桌面上，才使用以下命令。SIGUSR1 是这个适配器的显示请求，不关闭应用。不要自行开启调试端口或更改客户端。

```sh
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}"
systemctl --user is-active --quiet codex-meter-navigation.service && systemctl --user kill --kill-whom=main --signal=SIGUSR1 codex-meter-navigation.service
```

- 在壁纸模式下，也可直接点击左侧 Finances 和 More 之间的「刻度」。页面每 15 分钟自动刷新，Esc 或右上角关闭可返回。普通启动没有导航入口。用户明确要求主区域时，若适配器不可用，说明原因并告知备用入口，不自动改为右侧栏。
- 用户要求「独立窗口」、或未指定打开位置且应用内页不可用时，打开 Linux 独立设置窗口。已安装应用入口的 GNOME 桌面使用下方命令，由桌面会话托管，关闭窗口后自动释放。没有应用入口时，用 `/usr/bin/python3 -B` 调用本技能目录下 `scripts/settings.py` 的绝对路径，传入 `--dir <报告目录> --tz America/New_York`，通过桌面启动器或用户会话运行。窗口内右上角工具按钮或 Ctrl+, 打开偏好设置，左上角或 Ctrl+R 刷新。不要为独立窗口启动浏览器、侧栏或换肤管理器。

```sh
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}"
systemd-run --user --collect --property=ExitType=cgroup --description='刻度 · Codex 用量' -- /usr/bin/gtk4-launch local.Codex.TokenMeter
```

- 报告目录优先使用本地插件源所在的 Codex-Token-Meter/本机报告。没有本地源时，独立窗口可省略 --dir。时区按用户要求调整。窗口依赖 GTK 4、libadwaita 1.7+ 和 PyGObject。如果桌面环境不支持，说明情况并提供离线看板。
- 只有明确要求旧版侧栏、网页实时面板或完整看板时，直接用本技能的绝对路径运行 `python3 -B scripts/panel.py --dir <报告目录> --view sidebar --tz America/New_York`。用户指定完整看板时改用 `--view dashboard`。报告目录优先使用本地插件源所在的 Codex-Token-Meter/本机报告，可用 `codex plugin list --marketplace meter-local --json` 获取该插件的 marketplaceSource.source。没有对应的本地源时使用当前工作目录的 本机报告。时区按用户要求调整。
- 只使用命令实际返回的 127.0.0.1 地址，调用桌面工具 `open_in_codex`，参数 `placement` 为 `right`，`target` 为 `{"type":"browser","url":"命令返回的完整地址"}`。不需要外部浏览器。地址只用于当前用户的本机预览，不转发给别人。服务按需启动，30 分钟无访问后退出。已失效时重新运行命令。若本机无法启动面板，生成离线报告并说明手动刷新仅在实时面板中重新统计。
- 可见的用量界面每 15 分钟更新，优先读取本机快照。点击「立即刷新」可提前重新统计。仅打开页面时不创建定时任务。用户指定关闭页面后也定期更新时，先检查已有的本机定时器和 Codex 自动化，避免重复。Linux 本地源支持用 `/usr/bin/python3 -IB desktop/refresh.py --install` 安装用户级 15 分钟定时器，`--remove` 移除。用 `systemctl --user list-timers codex-meter-usage.timer` 核对，不需要模型调用。

## 模型表现

在 GPT 刻度页展开「模型表现」，或进入独立窗口里的同名页面。按主会话查看设置变化、最近输入与窗口大小、上下文压缩记录条数和最近时间。压缩条数按该主会话日志的不同时间戳统计，不受最近 8 条设置记录的限制。这些本机信号不能单独证明服务端换模或能力下降。最近活动的会话可能与当前聊天不同。

用户在「模型表现」中选择实际模型、推理档位与新会话或已有会话，点击「生成试卷」及「复制题目」，手动发给待测模型。将含卷号的整行回复粘贴回来，点击「本地评分」。每套包含 20 道动态题。发题会消耗模型用量。不要主动向其他会话发消息、读取答题密钥或提前展示答案。

同模型同档位前 5 次新会话成绩用于建立基准。比较后续新会话与该基准，连续两次低于基准至少 10 分且差值达到两个样本标准差才预警。已有会话、档位未知以及旧版八题只用于对照。均值区间和阈值只用于辅助分析。请区分本机设置变化、测验结果和服务端实际运行状态，样本不足时明确说明。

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
