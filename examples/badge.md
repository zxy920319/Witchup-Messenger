# 只读圆屏示例

在仓库根目录运行 `python -m http.server 8788 --bind 127.0.0.1`，打开
[本地示例](http://127.0.0.1:8788/examples/badge.html)。用完按 Ctrl+C 退出。
页面只回放合成快照，时间固定在所选场景，不读取个人配置或连接实际 Broker。
选「多个 Agent」后翻页查看服务。再依次选择「多个告警」「断开连接」「重新连接」。
断线应清空名称，恢复后只显示新一轮快照。单个来源过期时，其他新鲜读数仍可见。

## 与 Hub 和硬件的边界

沿用 [Hub 圆屏的布局假设](https://github.com/zxy920319/WuMode-Hub/blob/main/api/session-activity.md#round-display-preview)，
1.28 英寸，240 × 240 像素。这个尺寸用于网页验证，尚未选定硬件。
Hub 显示授权会话统计、等待对象和 HA 读数。这里消费
[Messenger v1 保留状态](../broker/README.md)，一个获准主题对应一个对象。
活跃数只计 running 和 busy 的 Agent，不能与 Hub 的会话数相加。
协议没有审批、等待输入或 CPU 字段，不能从 busy 推断审批请求。
不新增订阅协议，数据留在内存。仅展示公开名称和枚举状态，未知时省略名字。

在已有的 MQTT.js 会话中可以将下列代码接到页面的 `draw`，
替代演示场景按钮。调用方提供独立、只读的 MQTT 5 客户端，启用
`clean: true` 和 `resubscribe: false`，由应用负责身份、授权和连接错误。
示例使用本地实验已有的 observer 范围。不要将实验凭据移植到设备。

```js
import {watchBadge} from "../web/badge.js";
const stop = watchBadge(client, [
  "witchup/v1/agents/demo/status",
  "witchup/v1/services/demo/status",
], draw);
// 页面退出或授权变化时先调用 stop()，再关闭旧连接。
```

- 仅订阅具体授权主题，QoS 1。重连重新订阅，等待新的保留状态。
  订阅拒绝、断线或撤权时清屏。收到空保留消息后该项未知。
- 每个主题按 observed_at 去重，忽略晚到旧消息。按原 UTC 时间和 ttl_seconds
  过期，重发不续期。无可信时钟时保持未知，校时后重新读取。
- 服务 down、degraded、failed 或 Agent failed 优先显示。每页至多三行，
  长名独占一屏。使用左右键或按键翻页，异常数变化或重连后返回第一页。
  阅屏无需发布权限。不能把私密正文或账号标识放进 display_name。

## 移动连接取舍

| 方案 | 适用位置 | 接入和恢复 | 实机待测 |
| --- | --- | --- | --- |
| 私有 Wi-Fi 直连 | 家中固定位置，设备能访问私网 | 沿用 [MQTT 5 与 TLS 实验](../broker/DECISION.md)，每台设备使用可撤销的只读身份。失联清屏，恢复后重订阅。 | 漫游、证书与时钟、休眠重连、电池续航 |
| 手机通过蓝牙中继 | 外出且手机能访问私网 | 手机保留 Broker 身份和主题授权，仅转发相同的获准状态及原始时间。蓝牙断开立即清屏，重连由手机重新取得当前快照。 | 配对撤销、手机后台限制、分包、延迟和续航 |

首轮台架建议走私有 Wi-Fi，便于与现有 Broker 隔离实验对照。
外出时再评估蓝牙方案。本次没有实现中继、改 ACL 或连接硬件。
运行 `node --test test/badge.test.js` 检查快照、过期、断线与授权边界。
移除示例和读取器即可撤回，不影响 Hub、生产主题和发布器。
