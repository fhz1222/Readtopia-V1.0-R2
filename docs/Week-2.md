# Readtopia 第二周 · 开发与验证记录

第二周按 Day 8–13 交付，Day 14 用于复核问题和决定是否更换模型。

| 日程 | 结果 |
| --- | --- |
| Day 8 | 中文单栏和英文双栏样本各测 5 处，均返回原句，跨文档误跳 0。另测缩放、旋转、重复句、跨页定位和返回位置。 |
| Day 9 | 个人书架支持导入去重、搜索和确认删除。SQLite 保存 PDF 页码和滚动位置，TXT 保存滚动位置。页面重开后恢复阅读。 |
| Day 10 | 以同版 PDF.js 提取原文和反向偏移，按文档和阅读范围筛选。jieba 分词用于中文，英文保留专业缩写并转小写。BM25 与归一化向量各取前 15，用 RRF 去重后最多取 5 段。 |
| Day 11 | 16 道开发题全部参与对比。14 道可答题共 15 段必需证据，三种方法均覆盖全部区间。样本较短，本轮结果无法区分三种方法在长文档上的表现。 |
| Day 12 | 选文直接进入解释，整书问题走检索。后端为本次请求生成证据 ID。缺证据最多改写一次。 |
| Day 13 | SSE 逐条发送已通过证据 ID 校验的断言。可停止和重试。模型离线时展示可定位的原文候选。 |
| Day 14 | 复核后保留 4B 和 8K。当前开发集仍有必要要点遗漏，留在后续回归中追踪。 |

本轮材料沿用第一周的原创短样本，真实论文与长文档的定位和检索表现仍需独立验证。封存题未用于调试或评分。

测试结果为 4 项 Python 测试、6 项离线 Edge 回归和 2 项真实 Ollama Edge 回归通过。浏览器回归覆盖持久化书架、引用回跳、跨页选文、停止与重试。真实模型走通了 PDF 选文解释和整篇 PDF 问答。

## 开发集结果

- BM25、向量和 RRF 的宏平均 Recall@5 均为 100%。逐题命中和遗漏记录见 [检索报告](../evaluations/week-2-retrieval.json)。
- 真实 4B 最终复测答出 14 道可答题，标注的已输出断言均能由其所引原文支持。11/14 道覆盖全部必要要点。D01 漏答六月，D04 漏答同一分钟内采集，D10 漏答志愿者使用同一标记点。
- D15、D16 各改写查询一次，均提示材料不足且无引用。较早一轮 D13 把应排除的二十三分钟复述成两分钟。改为沿用提问语言、照录数字和条件后，D13 复测正确。细目见 [断言审阅](../evaluations/claims.csv)。
- 首字速度受模型加载、首次 CPU 向量计算和首条断言生成影响。本周未进行正式浏览器性能测量。

## 启动和复测

2026-12-22 续开发将整书回答改为原文证据摘录，支持分别检索跨章子问题。最终 **14/14** 道可答开发题覆盖全部要点，两道材料不足题均正确拒答。真实长书上同一批可答题由 5/7 提升到 7/7。取自原文的摘录也可能与问题无关，结果按每题的实际引用和必要要点人工复核。 [长书复测](Long-document-validation.md) · [逐题审阅](../evaluations/claims.csv)

在新机器上执行一次以下命令安装依赖和多语言向量权重。运行时从本地缓存加载。缓存未就绪时使用 BM25。 [FastEmbed 支持模型](https://qdrant.github.io/fastembed/examples/Supported_Models/) · [Ollama Chat API](https://docs.ollama.com/api/chat)

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/setup.ps1 -WithEmbeddings
uv run --locked pytest -q
```

沿用 [第一周记录](Week-1.md)里的 PDF.js 导出命令生成 `.local/zh.json` 和 `.local/en.json`，再运行下列命令。真实模型审阅的原始输出写入 `.local/week-2-answers.json`。

```powershell
uv run --locked python -m experiments.evaluate_retrieval
uv run --locked python -m experiments.audit_answers
cd frontend
npm.cmd run test:e2e
$env:READTOPIA_LIVE_TEST = '1'
npm.cmd run test:e2e
Remove-Item Env:READTOPIA_LIVE_TEST
```
