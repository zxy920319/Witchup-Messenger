# WuMode Messenger

WuMode Messenger 是 WuMode 的共享消息服务，独立维护仓库、构建和部署。用户在 WuMode Hub 查看通知、设置偏好和响应提醒。WuMode Home 可以直接接入消息服务。

## 职责与接口

| 组件 | 职责 |
| --- | --- |
| [WuMode Hub](https://github.com/zxy920319/WuMode-Hub/blob/main/api/README.md) | 管理用户会话、日历和提醒规则，提供通知中心与设置页面 |
| WuMode Messenger | 维护 MQTT Broker、通知状态、投递重试和跨设备同步，按偏好分发通知 |
| WuMode Home | 提供家庭事件和设备状态，执行设备操作并反馈结果 |

界面、日历和登录问题由 Hub 维护。消息去重、投递、Broker 和重连问题由 Messenger 维护。跨服务改动需要同时验证调用方和接收方。

## 开发与运维

- [服务接口与本地测试](SERVICE.md)
- [本地 MQTT 实验与主题登记表](broker/README.md)
- [1.28 英寸只读圆屏示例与硬件交接](examples/badge.md)
- [RP4 部署与恢复](production/README.md)

仓库由 Witchup-Messenger 更名为 WuMode-Messenger。RP4 继续使用原有部署目录、Compose 项目名、镜像、卷、网络别名、MQTT 主题和客户端标识。更名无需重建容器或重跑初始化脚本。每个发送端只保留一个活跃写入者。

## 早期规划

[实施方案](IMPLEMENTATION.md) 和 [任务规划](PLAN.md) 保留 2026 年 12 月 15 日的设计背景。当前任务进度以 Hub 的 MESSENGER 看板为准。
