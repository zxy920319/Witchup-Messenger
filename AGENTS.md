## 仓库变更的完成条件

- 所有仓库变更都要通过 Pull Request（PR）合并到约定的目标分支，包括代码、配置、文档、AGENTS.md 和未关联 Ticket 的直接修改。涉及多个仓库时，逐仓提交 PR 并核验合并结果。
- 验证改动后推送工作分支并创建 PR。按仓库要求完成检查和评审，在授权范围内合并。回读远端，确认 PR 已合并、目标分支正确且包含本次成果，向用户报告 PR 链接、目标分支和合并提交。有 Ticket 时同步回写证据。
- 本地提交、推送、创建 PR 或检查通过都只是中间进度。权限、评审、冲突或检查阻止合并时，明确报告未合并、阻碍和下一步。不得绕过门禁或把未合并的工作标为完成。

<!-- wumode:start -->
## WuMode 协作

从 `.wumode/project.yaml` 核对项目；若只有旧文件，继续读取 `.witchup/project.yaml`。只有 slug 时通过项目登记表核对 UUID。先运行 `wumode projects --access`，旧版 CLI 仍可用 `witchup projects --access`。按 Hub 来源和项目 UUID 匹配授权。新任务优先使用权限匹配的统一设备，已有执行保持原身份。`use_device_flag` 为真时全程使用 `wumode --device <设备 UUID> --project <项目 UUID>`，否则使用 `wumode --project <项目 UUID>`。旧命令名 `witchup` 仍指向同一套授权。用 `status` 核对设备、范围和有效期。旧版 CLI 不支持此查询时先检查版本和已知设备。默认列表缺项或离线时请先排查连接，不要直接要求重新授权。

用同一前缀向 `overview`、`history` 的标准输入传入 `{}`，核对已发布指令和任务。跨项目先查接口所属项目的权威文档与授权。使用 Memory 前运行 `memory status`。无法访问时说明验证缺口，不推断批准或发布状态。

产品设计、评审和协作取舍按需查 WuMode Memory 的 data/spaces/wumode/space.md。旧路径 data/spaces/witchup/space.md 仍指向同一入口。Hub 确认来源切换前沿用当前发布版；切换后核对共享正文 reference:wumode-collaboration 与当前主分支提交。旧宪章 ID reference:witchup-collaboration 仍解析到同一正文。无权、离线或版本不一致时说明缺口，暂停相关判断。保留本仓库特有规则，不复制全文。

用户要求创建项目时，先查目标工作区 `project_create` 为真的连接，核对 `status` 中的 `workspace_scopes["project:create"]` 后按 WuMode 技能调用 `manage` 的 `create_project`。旧技能名 witchup 仍可读取。新项目访问权单独核对。目标不明确时先确认，拒绝后不得切换身份重试。
<!-- wumode:end -->
