# Readtopia · 知识发现本地预览

Readtopia 在 Windows 本地从文本型 PDF 和 UTF-8 TXT 中寻找容易漏掉的细节和出乎意料的结论。打开应用先看到一封小蓝的来信，展开可以查看发现、读原文或收藏摘录。点「继续阅读」可恢复上次的位置。Ollama 离线时，已保存来信、书架和摘录仍可使用。

## 启动

需要 Python 3.12、uv 和 Node.js 22.13 或更新版本。在项目目录运行一次安装脚本，前端和后端分别使用 `package-lock.json` 与 `uv.lock`。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/setup.ps1 -WithEmbeddings
```

`-WithEmbeddings` 把 MiniLM 多语言向量模型下载到 `.local/embeddings`。运行时只读取本地缓存。未安装权重时可使用关键词检索，安装后重启服务即可启用融合。双击 [start-readtopia.cmd](start-readtopia.cmd) 启动并打开浏览器。服务只监听 `http://127.0.0.1:8765`，自动创建并迁移 SQLite。按 Ctrl+C 退出。用下面的命令可启动服务而不打开浏览器。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1 -NoBrowser
```

已安装 Ollama 或把官方 Windows 便携版解压到 `.local/` 后，在一个终端启动模型服务，再在另一个终端执行一次权重下载。权重齐备后，启动和阅读不需要网络。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/ollama.ps1
```

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/ollama.ps1 -Pull
```

模型为 `qwen3.5:4b-q4_K_M`，默认 8192 上下文，关闭云端推理和思考，并限制并发为一。启动后在页面右上角刷新模型状态。首次下载需要几 GB 磁盘空间。Ollama 的独立服务地址和数据目录可配置。 [Ollama Windows 下载](https://ollama.com/download/windows) · [Ollama 本地配置](https://docs.ollama.com/faq)

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| `READTOPIA_DATA` | 项目 `data/` | SQLite 和原文副本 |
| `READTOPIA_PORT` | `8765` | 阅读台监听端口 |
| `READTOPIA_OLLAMA` | `http://127.0.0.1:11434` | Ollama 回环地址 |
| `READTOPIA_MODEL` | `qwen3.5:4b-q4_K_M` | 已安装的本地模型 |
| `OLLAMA_MODELS` | 项目 `.local/models/` | 权重目录，由 Ollama 启动脚本使用 |

## 试读

- 首页有标记为「示例」的小蓝来信。点「看看发现」展开，每段原文都可以跳回样本文档。点「换一条」可以继续浏览其他示例。
- 从左侧打开中文单栏、英文双栏或 TXT 样本，也可打开自己的文件。样本中的试验与数值是为定位和评测编写的虚构数据。每次最多读取 32 MiB。加密或损坏的 PDF 显示打开失败原因，扫描页保留原版式。
- 小蓝默认从可确认已读的原文取材。PDF 使用进度页之前已索引的正文，TXT 使用选段确定的阅读范围。需要扩大范围时，在该书的伴读栏勾选「允许小蓝探索全书」。本地模型会在空闲时补充来信。
- 拖选一段原文，可跨相邻已加载页面。在伴读栏填问题并点击「解释选段」。右栏按页显示选文。点击引用后，准确定位时标亮原句，遇到无法唯一匹配的重复句时显示页级提示。
- 已导入的书保存在个人书架。再次打开时恢复页码和滚动位置。清除选文后可向当前文档提问，选择已读范围或整篇。回答逐条显示，生成中可停止，结束后可重试。
- [R3 知识发现方案](docs/Readtopia-V1.0-R3-Discovery.md)记录来信、原文核对和迁移验收要求。
- [第二周记录](docs/Week-2.md)汇总书架、检索和流式回答验收。
- [历史开发记录](docs/Week-3.md)包含湖畔插画的来源。 [Day 22–24 记录](docs/Week-4-Discovery.md)包含摘录回顾与理解练习的实现背景。

## 验证

```powershell
uv run --locked pytest -q
cd frontend
npm.cmd run test:e2e
```

Windows 端到端测试默认用 Microsoft Edge，测试服务使用 8767 端口和隔离的本地数据库。离线回归测试把模型指向未启用的测试端口。要使用真实 Ollama 再跑一次伴读链路，在 `frontend` 目录设置 `$env:READTOPIA_LIVE_TEST = '1'` 后运行相同命令，测试完执行 `Remove-Item Env:READTOPIA_LIVE_TEST`。

## 数据与设计

- SQLite 保留已导入文档、所用 PDF 解析快照和经过核对的选区。PDF 锚点包括原始文件 SHA-256、文件页序、原文本项和 UTF-16 偏移、原句及邻近文本和 PDF 矩形。每页规范化区间使用 Unicode 码点。TXT 使用原始 UTF-8 文件的 SHA-256 与字符区间。
- PDF.js worker、字体映射与解析资源随构建产物提供。服务端限制 Host、Origin 和启动会话令牌，正文按普通文本呈现，浏览器只访问 Readtopia 同源接口。 [PDF.js API](https://mozilla.github.io/pdf.js/api/draft/module-pdfjsLib.html) · [OWASP 跨站请求防护](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
- 私人原书、权重、封存材料以及随包设计原稿都在 Git 排除范围内。项目保留原方案和本地设计资料。样本 PDF 自制，中文子集字体来自 [Noto Sans SC](https://github.com/google/fonts/tree/main/ofl/notosanssc)，随样本附 [OFL 字体许可](output/pdf/OFL-NotoSansSC.txt)。
- [第一周记录](docs/Week-1.md)记录构建验收、评测题封存方式及模型实验。
