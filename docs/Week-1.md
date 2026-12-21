# Readtopia 第一周 · 开发与验证记录

开发范围采用产品方案第 5 节 Day 1–6。Day 7 为缓冲。第 4.2 节的选文分支已接通，整书检索、缺证据查询改写、流式交互分别按 Day 10–13 排期。

| 日程 | 交付物 |
| --- | --- |
| Day 1 | 本地 Git、依赖锁、Windows 安装与启动、SQLite 初始化迁移。同源接口要求本机 Host、合法 Origin 和进程级会话令牌。 |
| Day 2–3 | 使用原创中文单栏 PDF、原创英文双栏 PDF 和 UTF-8 TXT 样本。开发集填写 D01–D16，其中 14 道可答题、2 道材料不足题。 |
| Day 4 | 两份独立材料对应 H01–H10。封存内容位于本地忽略目录 `evaluations/heldout/`，公开目录只有占位和指纹。PDF.js worker 与解析资产随前端部署。 |
| Day 5 | 保留逐页原始文本项、变换矩阵、文本项偏移、规范化字符反查、跨页切分和 PDF 矩形。缩放与旋转后重新投影。 |
| Day 6 | 后端按段映射周边语境并校验选区。每次请求分发临时证据 ID。无效 ID 触发材料不足，合法引用可回到原文。 |

## 证据数据

`evaluations/questions.csv` 记录问题、检索范围、必要结论或缺失条件。`evaluations/evidence.csv` 记录使用同版本 PDF.js 导出并逐条根据短原文定位的证据。每条区间为 Unicode 码点的左闭右开区间。多页证据按页分行。封存题使用不同主题和独立文档，未提供给开发调参或试跑使用。发布前按方案补充真实论文与更广的版式样本。

已有的断言审阅模板 `evaluations/claims.csv` 用于后续正式评分。第一周回归检查的是锚点、请求校验和证据导航。语义忠实度、Recall@5、Day 26 留出评分需要后续单独记录。

导出文本项和反查表，重新计算公开开发集区间，以及验证本地留出集。

```powershell
node --experimental-strip-types frontend/scripts/export-fixtures.mjs output/pdf/lake-report-zh.pdf .local/zh.json
node --experimental-strip-types frontend/scripts/export-fixtures.mjs output/pdf/trail-report-en.pdf .local/en.json
uv run --locked python experiments/label_questions.py
uv run --locked python experiments/label_questions.py --verify-seal
```

封存校验覆盖两份 PDF、题目和证据表的 SHA-256。到 Day 26 再打开本地题表。需要迁移开发机时，单独复制整个忽略目录和指纹文件，保持材料与金标准一致。

## 模型实验

使用 `uv run --locked python -m experiments.benchmark_context` 复测。每个上下文用同一短材料测一次冷启动、一次热启动，再用长材料做压力测试。输入长度以 Ollama 返回的 prompt token 数为准，处理器比例取运行中模型的内存分配，显存峰值取 NVIDIA 设备采样。详见 `evaluations/performance.csv`。这里记录本地 Ollama API 正文首字，浏览器提交到渲染的正式性能指标按第 6.3 节另测。

2026-12-21 在 RTX PRO 1000 Blackwell Laptop 8 GB、Ollama 0.40.25 上跑完一组 4B Q4_K_M 实验。两档实际上下文分别为 8192 和 16384。六次请求均读对材料中的两项数值，运行中模型均显示 100% GPU。

| 上下文 | 短输入 tokens | 短输入冷启动首字 | 短输入热启动首字 | 长输入 tokens | 长输入首字 | 峰值显存 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8K | 81 | 105.828 秒 | 0.052 秒 | 5845 | 6.159 秒 | 3950 MiB |
| 16K | 81 | 4.163 秒 | 0.049 秒 | 11741 | 4.598 秒 | 4222 MiB |

8K 的冷启动是此机器本轮首次加载和推理，包含一次明显启动等待。本组样本按 8K 后 16K 的顺序执行，各档只有一次冷启动和一次热启动。保留方案默认的 8K，作为日常伴读设置。

## 工程回归

Python 侧 3 项通过，覆盖错误 Host、错误或缺失 Origin、无令牌和旧令牌、文档范围以及无效证据 ID。Edge 离线 4 项通过。两份样本各 5 个选段均回到原句，另测同页重复句、跨页、缩放、旋转、返回位置和 TXT 的 Unicode 字符区间。另在 1280 × 720 浏览器中实测了文件选择器、鼠标拖选、真实模型解释与引用回跳。该记录仅涵盖本轮样本。

真实 4B 浏览器测试通过。首次实测将可答题误判为材料不足，调整输入为带编号的原文、把空断言列表作为拒答结果后，模型答出「六个无雨日」，引用可回到原句。针对同一选段追问第二天平均风速，界面显示「当前材料不足」，并且没有生成引用。

## 本地数据

浏览器会话令牌只在内存中使用。正式数据默认位于 `data/`。备份当前预览时，先退出 Readtopia，再复制整个数据目录。还原时用 `READTOPIA_DATA` 指向备份副本后启动。原方案和私有视觉资料留在 `docs/`，两个设计原稿已从 Git 排除。

