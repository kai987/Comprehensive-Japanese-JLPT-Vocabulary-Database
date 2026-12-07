# CI/CD 缓存与发布流程

## 触发规则

- PR 到 main：Python 3.10/3.12 与 Web 测试；新提交取消过时测试。开发分支 push 不再与 PR 重复运行相同的 CI。
- main push：原有 Python/Web 回归；涉及 web、scripts、requirements 或 Pages 工作流时触发部署。
- 每月 5 日 02:15 UTC：重新获取词典，重新生成公开词库；仅数据维护，不是定时开发。
- 手动运行 Public vocabulary Pages：默认复用合格缓存；refresh_catalog=true 强制重建。
- 新的 main 部署取消已过时的 Pages 工作流；发布失败保留上次成功站点。

## 三个独立作业

catalog 和 frontend 并行。catalog 依据 Python 数据代码、冷构建脚本、requirements 的内容指纹恢复已验收公开词库。缓存通过 SHA-256 清单、来源白名单、最低数据量、31 天快照时限和完整五十音索引检查后，完全跳过原始数据下载及 SQLite 重建。无可用缓存、数据代码改变、快照过期、月度刷新或强制刷新时走冷构建。缓存可能因 GitHub 容量或清理策略被删除，不作为持久数据库。

冷构建并行获取三个数据源，保持 HTTPS 证书校验；每次连接最多 10 秒、每次传输最多 75 秒、最多一次重试。Tomoshi 固定发行版和 GitHub Release SHA-256，可独立恢复压缩包。任何下载失败、主词典/例句快照不匹配、许可不符或完整性失败时，不生成可发布的部分词库。

frontend 仅构建 UI，使用 npm 下载缓存，不需要词典输入；Python 测试使用 pip 下载缓存。当前项目没有 npm lockfile，暂按 package.json 的哈希使用 npm 缓存并保留 npm install；不宣称间接依赖已锁定。

deploy 汇集本次构建的两个 artifact，重新核对数据清单后才进行 GitHub Pages 发布。只有 deploy 作业拥有 Pages/OIDC 写权限。传输 artifact 保留 1 天，公开词库缓存仅存已验证的 JSON 和校验清单，不存考试资料、个人学习数据或 BCCWJ/JEV 数据。运行摘要显示 Catalog reuse: true/false 及数据版本。

首次部署需要成功完成冷构建才能产生缓存；外部站点不可用时仍可能失败，但不再长时间重复等待。实际冷热构建耗时以 Actions 日志为准。

## Pages 工作流配置检查

修改 pages.yml 时，PR 触发只读 validate 作业，让 GitHub 在合并前验证工作流本身；PR 不构建全量数据、不写入公共缓存、不部署。临时目录通过执行器启动后的 RUNNER_TEMP 写入 GITHUB_ENV，避免在 job-level env 使用不支持的 runner context。

## EDRDG 网络故障恢复

官方曾公布的镜像已停运；第三方 Jitendex 归档目前缺少全语言 JMdict_NG，不自动以日英/旧格式取代主词典。正常冷构建新增独立 EDRDG 原始压缩文件对缓存：只接受 NG 1.10、同一日期、gzip 完整且 SHA-256 一致、31 天以内的双文件，并仅在成功全量构建后缓存。月度与强制刷新不使用旧缓存。

本次紧急恢复使用已成功部署的 GitHub Actions run 47755180492 / artifact 16033146084，核对其 GitHub 公布的 SHA-256、2026-12-07 原始词典快照和实际统计，从其 219,427 个公开词条的有效表记读音对重新生成五十音索引，不重新构造或降级释义、例句和等级。保留原日期、许可和来源，manifest 记录恢复来源。仅在普通 main 部署且 EDRDG 连接失败时允许该一次性种子路径；不在月度或强制更新时用旧数据冒充新快照。该历史 artifact 有效期有限，首次成功恢复后使用已封存的公开词库缓存。缓存被删除、产物过期且网络不可用时安全停止，不发布残缺数据。以后成功下载的原始文件对可在索引/构建代码变化时独立复用。此方案不能修复外部服务器本身。
