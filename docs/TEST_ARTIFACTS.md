# BattDock 日常测试入口与产物保留

在包含根目录 `AGENTS.md` 的工作区执行。测试使用 Python 3.12、PyInstaller、Inno Setup 6 和 Windows PowerShell。只跑单测时只需项目 Python 依赖。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ./tools/build_test.ps1 -Version v2.7.8-test.1
powershell -NoProfile -ExecutionPolicy Bypass -File ./tools/build_test.ps1 -Version v2.7.8-test.2 -Package None
powershell -NoProfile -ExecutionPolicy Bypass -File ./tools/build_test.ps1 -Version v2.7.8-test.3 -QaScript ./my_qa.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File ./tools/cleanup_test_artifacts.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File ./tools/cleanup_test_artifacts.ps1 -Execute
```

`-Package` 支持 `Both`、`Portable`、`Setup`、`None`，默认构建两种包。机器存在多个 Python 或 Inno Setup 时可使用 `-PythonExe` 和 `-IsccExe`。清理默认预览，输出文件数与逻辑大小。

## 目录与来源

每次运行使用主仓库的 `release/test_builds/managed/vX.Y.Z-test.N_<UTC 时间戳>/`。同一仓库的关联工作树共用该目录和配额。

| 来源 | 受管理位置 | 生命周期 |
| --- | --- | --- |
| Python 单测和回归 | `scratch/temp`、`scratch/pycache`、`evidence/unittest.log` | 成功回收临时目录，日志长期保存 |
| PyInstaller Windows EXE、规格和缓存 | `scratch/dist`、`scratch/work`、`scratch/pyinstaller-cache` | 成功回收；用于打包和 QA |
| Portable ZIP | `packages/*-Windows-x64-Portable.zip` | ZIP 完整性验收后按成功包配额保存 |
| Inno Setup 安装包和编译输入 | 发布候选在 `packages/*-Setup.exe`，安装脚本在 `scratch` | 独立测试安装标识，成功包按配额保存 |
| QA 解压及程序启动 | `scratch` 下的解压、运行和 WebView2 数据目录 | QA 完毕并确认退出后回收 |
| 安装和卸载验证 | QA 使用 `scratch` 作为安装目标并隔离测试配置 | 由 QA 等待安装与卸载结束，再返回退出码。交互桌面的注册表和快捷方式由测试卸载器处理 |
| Git Worktree | Git 登记的源码工作区 | 普通测试直接用现有源码工作区，产物集中到主仓库。开发工作树由开发者核对后用 Git 正常卸载 |
| 截图、日志、错误摘要和报告 | `evidence`、`TEST_REPORT.md`、`SHA256SUMS.txt` | 长期保留 |
| Codex 或 Antigravity 增加的临时验证 | 通过同一入口及 `-QaScript` 接入 | 与该运行一起自动回收 |

## QA 脚本协议

QA 脚本从仓库根目录启动。入口提供 `BATTDOCK_TEST_RUN`、`BATTDOCK_TEST_SCRATCH`、`BATTDOCK_TEST_EVIDENCE`、`BATTDOCK_TEST_PACKAGES`。构建后的 EXE 在 `$env:BATTDOCK_TEST_SCRATCH/dist/BattDock/BattDock.exe`。运行入口将临时目录、Python 字节码、PyInstaller 缓存、LocalAppData 和 WebView2 数据目录指向 scratch。使用已打包程序的测试标识，且在调用安装向导时显式选择 scratch 下的新安装目录。

验证脚本应等所有启动的测试进程结束。以退出码 0 表示通过，失败应返回非零。将截图、操作日志及最小复现写到 evidence。自定义 `TEST_REPORT.md` 如需引用证据，应使用 evidence 的相对路径。解压、临时配置和大体积调试数据写到 scratch。若需要实际安装和卸载，使用隔离的 Windows 测试环境；入口自动管理测试文件，安装器管理系统登记。

## 生命周期与边界

- 入口先恢复已中断且独占锁已释放的运行，再执行单测、选定打包和 QA。测试子进程继承运行锁，持锁期间保留现场。完成后保存报告、校验和及 `evidence/cleanup.log`。
- 成功后回收 scratch。保留最近两次实际产出安装包或便携包的成功运行，纯单测通过不会挤占包配额。
- 最近三次失败保留完整 scratch。较旧失败回收 scratch，保留包、报告、校验记录、日志和证据。需要长期保留的最小复现应在 QA 阶段写入 evidence。
- 清理只认固定根路径内的版本、时间戳和登记文件。检查所有层级的符号链接、目录联接和重解析点。受保护记录、路径不符、运行占用或删除异常均有输出。
- 正式发布仍使用原有 `tools/build_release.ps1`。旧式测试目录、现有开发工作树及历史发布目录按现有规则人工核实处理。

## 双工具规则核验

Codex 和 Google Antigravity 都从检出的项目根目录读取 `AGENTS.md`。两者使用同一 PowerShell 入口和同一份磁盘登记，配额与清理结果由脚本执行。

- Codex 官方文档说明会将发现的 `AGENTS.md` 项目规则纳入上下文。本次在 Codex 会话中执行并验证了入口。 [Codex 文档](https://developers.openai.com/codex/guides/agents-md)
- Antigravity 官方文档将仓库根目录的 `AGENTS.md` 列为 App、CLI 和 IDE 的工作区规则来源。本机发现 Antigravity Desktop，但未取得其当前会话的已加载规则日志。此项为官方配置核验。 [Antigravity 规则文档](https://antigravity.google/docs/rules/)

## 验证记录

全量 74 项单测通过。独立样本覆盖预览、重复执行、成功包和失败现场配额、报告与校验记录保护、正式目录保护、联接点拦截及异常退出恢复。

Windows 真实测试构建生成了 EXE、Portable ZIP 和 Setup。QA 解压验证测试版文件属性和主页面资源后，入口自动清理 1,365 个临时文件，逻辑大小 204.01 MiB。另一次 QA 以退出码 17 结束，验证了失败报告、摘要、复现和临时目录的保留。运行中清理实测跳过被独占的目录，并核对了父端关闭后子进程仍可阻止回收。安装卸载桌面流程与 Antigravity 会话实际加载待验。
