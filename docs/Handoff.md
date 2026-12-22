# Readtopia 开发交接

## 当前状态

第一周和第二周的 Windows 本地阅读台已具备书架、PDF/TXT 阅读、进度恢复、选文伴读、整书检索和引用回跳。随后用《树上的男爵》的 30 章 UTF-8 TXT 副本做了长文档验证。工作区保留现有修改，尚未提交本轮交接前的工作。 [第二周开发记录](Week-2.md) · [长文档验证报告](Long-document-validation.md)

2026-12-22 已完成交接待办。整书问答改为由本地模型选取原文句子编号，由后端返回原文并分配引用。真实长书浏览器复测覆盖了跨章答复、回跳和已读范围内的部分答复。

Day 15–21 的家园、动物、阅读阳光和菜园已经完成。Day 22–24 接入了小蓝发现卡、知识花园和离线回顾。待进入 Day 25–30 的删除与备份验收、留出题评测和发布检查。 [第三周开发记录](Week-3.md) · [Day 22–24 开发记录](Week-4-Discovery.md)

## 已知结果

| 阶段 | 实测结果 |
| --- | --- |
| 长文档基线 | 修复 CRLF 段落切分后，融合检索命中 7/8 个标注区间。浏览器引用回跳 3/3，已读限制和阅读位置恢复通过。整书可答题 5/7 完整，两道资料不足题正确拒答。 |
| 第一轮质量改动 | 按问号拆分显式子问题、独立检索，并让本地模型核对草稿。L02 补齐树种，L07 的天数改对但漏答日期，前端全书组合题实测未通过。L05 多出一个原文未支持的参与者，说明模型自行复核仍可能添错。该版 Python 测试 6 项通过。一轮 Playwright 回归因测试服务器启动超时而中止。 |
| 交接时的代码 | 多子问题同时利用各自和完整问题的召回结果。整书输出使用带引用的连续原文摘录，服务端核对摘录是否实际出现在对应片段；前端提示缺证据的子问题数量，并为整书结果显示「麻薯找到的原文」。这一版通过了 TypeScript/Vite 构建和临时服务启动。整书回归、真实模型答案和浏览器部分答复仍待验证。 |

续开发后，选出的原文由后端直接读取。短篇开发集 14/14 道、真实长书 7/7 道可答题在同题回归中覆盖了全部要点，两组各两道材料不足题均正确拒答。模型仍可能选到相似事件的原句，本轮结论来自逐题人工核对。留出题仍封存。 [长书复测](Long-document-validation.md) · [开发题审阅](../evaluations/claims.csv)

## 代码与数据

- [backend/app/documents.py](../backend/app/documents.py) 保留原始字符偏移并处理 CRLF、LF 和单个 CR。
- [backend/app/streaming.py](../backend/app/streaming.py) 管理问题拆分、子问题召回、原文编号匹配和 SSE 响应。单次请求仍最多改写查询一次。选文解释继续使用原有生成分支。
- [frontend/src/api.ts](../frontend/src/api.ts) 与 [frontend/src/main.tsx](../frontend/src/main.tsx) 接收部分答复状态并显示提示。
- [tests/test_backend.py](../tests/test_backend.py) 含 Windows 换行原始偏移、子问题引用编号隔离和部分答复状态用例。
- `.local/树上的男爵.txt` 是测试副本。`.local/long-book-fixed.json` 和 `.local/long-book-browser-fixed.json` 保存长文档基线，`.local/long-book-quality.json` 保存第一轮质量复测。`.local/` 已被 Git 忽略，`docs/books/` 中的原书仍显示为未跟踪。

## 后续复测入口

1. 对当前代码运行 `uv run --locked pytest -q`，再在 `frontend/` 运行 `npm.cmd run build` 和浏览器回归。Playwright 默认测试端口为 8767。
2. 使用本地 Ollama 和隔离书架重新导入 TXT。沿用原来的 7 道可答题及 2 道材料不足题，按每道题的必要要点和实际引用逐条核对。第一轮的本地驱动脚本为 `.local/validate_long_quality.py`，浏览器驱动为 `.local/quality-browser.mjs`，两者默认使用临时端口 8770。复测时使用独立输出文件保留基线。
3. 优先复核 L02 的两个问项、L05 的无依据细节和 L07 的两个独立出处。用浏览器检查 L07 在全文范围和仅已读范围下的行为，确认后者能保留有证据的部分并明确提示缺失。
4. 记录首次和热启动的首条摘录耗时。续开发的原始结果在 `.local/long-book-handoff-review.json`，运行脚本为 `.local/validate_long_handoff_review.py`。
