# 医学论文投稿辅助工具

本地网页工具，用于辅助医学论文按目标期刊 author guidelines 做投稿合规检查。工具不直接调用 AI API：它抽取主文稿和指南信息，生成可复制到网页端 AI 的审查提示词；你把 JSON 结果粘贴回来后，工具生成两个 Word 文件。

## 功能

- 顶部可在“投稿辅助”和“选刊辅助”之间切换，两个流程复用同一个本地端口。
- 上传 `.docx` 主文稿并输入期刊名称。
- 生成 author guidelines 搜索候选入口，也支持填写已确认 URL、粘贴指南关键摘录、上传指南 PDF。
- 前端字段区分：
  - 主文稿 DOCX：必填。
  - 期刊名称：必填。
  - Author guidelines 来源：可选辅助；不填时提示词会要求网页端 AI 自行检索官方指南。
- 有 URL 时，提示词会直接附上 author guidelines 地址，让网页端模型优先打开解析；只放短摘录兜底，避免长指南占用大量上下文。
- 同一次上传会生成两个可复制提示词：
  - 网页端 AI 审查提示词：查找/解析目标期刊 author guidelines，并输出可粘贴回本地工具的 JSON。
  - Cover letter 生成提示词：要求网页端 AI 阅读完整稿件、查询期刊 cover letter 要求，并生成约 200 词英文 cover letter。
- 抽取 title page、abstract、keywords、declarations、图表/参考文献/补充材料线索。
- 生成外部 AI 审查提示词，强制要求图表、参考文献、补充材料只评论不修改。
- 粘贴 AI JSON 后逐条勾选允许写入 clean 版的建议。
- 输出：
  - `manuscript_clean.docx`：无批注、无修订痕迹，只包含已勾选的安全合规轻改。
  - `manuscript_review_tracked_comments.docx`：包含真实 Word 修订和中文批注；受保护内容只批注。
- 输出时自动应用通用排版规则：全文 Times New Roman 10 号、1.5 倍行距、行号、页码、Introduction 到 Conclusion 一级标题编号、正文段落首行缩进 1.5 字符、摘要不缩进、表格上下边框 1.5 磅、表内字体 9 号。
- title page 作者单位编号、共同第一作者 `#`、共同通讯作者 `*` 和相关说明由提示词要求 AI 检查；工具根据你粘贴回来的 JSON 生成 clean 修改或批注。

## 选刊辅助

选刊辅助页面内置两份默认材料，并支持在页面后台上传替换：

- `选刊提示词V1.docx`
- `友好期刊池_V1.0_含平台系统预警.xlsx`

页面收集项目编号、英文题目、分值范围/客户要求、既往投稿期刊及状态。后台会解析启用中的 DOCX 提示词和 XLSX/XLSM 期刊池，把提示词全文、期刊池表格文本和项目信息整合为一份完整可复制的选刊任务文本。上传材料会写入本地 `data/` 目录并长期替换默认材料；未上传时回退使用内置默认文件。

选刊辅助支持两种运行模式：

- 手动辅助：页面生成完整任务文本；你复制到网页端 GPT，把返回结果粘贴回页面，工具生成 `journal_selection_result.docx` 和 `journal_selection_result.xlsx`。Markdown 表格会尽量转换成 Word 表格，并在 Excel 中按表格拆分为独立 sheet。
- API 自动化：你在页面输入自己的 OpenAI API key 和模型名，工具把同一份完整任务文本通过 OpenAI Responses API 发送给模型，并自动生成同一组 Word/Excel 输出。API key 只用于本次请求，不写入本地会话或历史。

页面会在本地 `data/` 目录保存最近 10 条选刊历史任务，包括任务文本、项目摘要、GPT 返回原文和已生成的 Word 下载记录。超过 10 条后自动只保留最新记录。

普通本地网页按钮不会直接控制 GPT 网页；需要网页端半自动发送时，仍可由 Codex 通过 Chrome 插件执行。

## 运行

本项目依赖 `python-docx`、`lxml` 和 `pypdf`。在当前 Codex 桌面环境中可直接使用内置 Python：

```bash
/Users/a682/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 app.py
```

默认会监听所有网卡，局域网内同一 Wi-Fi/内网设备可访问：

```text
http://127.0.0.1:8765
http://你的局域网IP:8765
http://你的电脑主机名.local:8765
```

启动时终端会打印实际可用地址。`127.0.0.1` 只适合本机；手机或另一台电脑应使用局域网 IP 或 `.local` 主机名。

可通过环境变量调整监听地址、端口和显示出来的固定地址：

```bash
APP_PORT=8766 /Users/a682/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 app.py
```

```bash
APP_HOST=0.0.0.0 APP_PORT=8765 APP_PUBLIC_URL=http://manuscript-tool.local:8765 /Users/a682/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 app.py
```

固定地址建议：

- 局域网内优先使用 macOS 的 `.local` 主机名，例如 `http://MacBook-Pro.local:8765`，通常不受 IP 变化影响。
- 如果希望固定为 `http://192.168.x.x:8765`，需要在路由器里给这台电脑做 DHCP 地址保留。
- `APP_PUBLIC_URL` 只负责让工具启动时显示你约定的固定访问地址；DNS、路由器或内网域名解析仍需在网络侧配置。
- 如果只想本机可用，可用 `APP_HOST=127.0.0.1` 启动。

## macOS 后台运行与崩溃自动重启

当前 macOS 本机推荐用 `launchd` 后台守护方式运行。安装后服务会在登录时自动启动，异常退出后自动拉起，并把日志写入本地 `data/logs/`。

安装并启动后台服务：

```bash
/Users/a682/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 packaging/macos/manage_launchd.py install
```

查看运行状态和健康检查：

```bash
/Users/a682/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 packaging/macos/manage_launchd.py status
```

查看最近日志：

```bash
/Users/a682/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 packaging/macos/manage_launchd.py logs --lines 120
```

重启服务：

```bash
/Users/a682/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 packaging/macos/manage_launchd.py restart
```

卸载后台服务：

```bash
/Users/a682/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3 packaging/macos/manage_launchd.py uninstall
```

后台服务默认使用：

```text
APP_HOST=0.0.0.0
APP_PORT=8765
SUBMISSION_ASSISTANT_DATA_DIR=./data
```

启动状态会写入 `data/runtime/status.json`。标准日志在 `data/logs/submission-assistant.log`，错误和 traceback 在 `data/logs/submission-assistant.err.log`。

## Windows 便携版打包

远端 Windows 用户优先使用便携 zip：解压后双击 `SubmissionAssistant.exe`，程序会启动本机服务并自动打开浏览器。默认只监听 `127.0.0.1`，不开放局域网。

在 Windows 10/11 x64 电脑上安装 Python 3.11+ 后，在项目根目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1
```

如果电脑里有多个 Python，先确认已安装 Python 3.11+：

```powershell
py -0p
```

如果 `py -0p` 显示 `Unknown option: -0`，说明这台电脑的 `py` 不是 Windows Python Launcher，而是旧 Python 可执行程序。请改用下面命令查看实际 Python：

```powershell
where python
python --version
```

安装 Python 3.11+ 后，如果脚本仍找不到它，可以显式指定路径：

```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1 -PythonExePath "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe" -PipIndexUrl http://mirrors.aliyun.com/pypi/simple/ -TrustedHost mirrors.aliyun.com -SkipPipUpgrade
```

如果 `.venv-windows-build` 曾经用 Python 3.6/3.7 创建过，脚本会尝试自动删除并重建。也可以手动清理后重跑：

```powershell
Remove-Item .venv-windows-build -Recurse -Force
```

脚本会创建 `.venv-windows-build`、安装依赖、运行测试、执行 PyInstaller，并输出：

```text
release\SubmissionAssistant-windows-portable.zip
```

如只想快速验证打包流程，可跳过测试：

```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1 -SkipTests
```

如果安装依赖时报 `SSL EOF occurred in violation of protocol`、`Could not fetch URL https://pypi.org/simple/...` 或 `No matching distribution found`，通常是当前 Windows 网络无法稳定访问 PyPI。可改用镜像并跳过 pip 自升级：

```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1 -PipIndexUrl https://pypi.tuna.tsinghua.edu.cn/simple -TrustedHost pypi.tuna.tsinghua.edu.cn -SkipPipUpgrade
```

如果目标电脑完全不能联网，可在一台能联网的 Windows 电脑上先下载离线依赖：

```powershell
py -3 -m pip download -r requirements-build.txt -d wheelhouse
```

把 `wheelhouse` 文件夹复制到项目根目录后运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\windows\build_windows.ps1 -Offline -Wheelhouse .\wheelhouse -SkipPipUpgrade
```

发布给远端人员时，只发送 `SubmissionAssistant-windows-portable.zip`。远端人员不需要安装 Python，也不需要安装 LibreOffice。

## AI JSON 格式

网页端 AI 应返回严格 JSON：

```json
{
  "issues": [
    {
      "id": "S001",
      "section": "abstract",
      "location": "Abstract paragraph 1",
      "issue_type": "length_limit",
      "severity": "medium",
      "original_text": "原文短文本",
      "suggested_text": "建议替换文本",
      "allow_clean_edit": true,
      "comment": "中文批注",
      "rationale": "指南依据"
    }
  ]
}
```

图表、参考文献、补充材料相关建议即使 JSON 里误写 `allow_clean_edit: true`，工具也会强制改为只批注。
