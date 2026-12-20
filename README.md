# 教材精讲 / Textbook notes

一个同时支持 **DeepSeek Harness (DSH)** 和 **OpenAI Codex** 的教材精讲插件。把教材 PDF 和节号交给它，它会整理出一份可以直接复习的 Word 文档：不只摘抄结论，而是把书上省略的中间步骤、成立条件和易错点补出来。

## 生成什么

- 正文第一节固定为“本节研究什么”，直接交代研究对象、要回答的问题和结论。
- 关键公式按“出发点 → 为什么能用 → 中间步骤 → 结果 → 边界条件”展开。
- 遇到真正容易卡住的知识点，配一个专门命中该难点的例题：先说明卡在哪里，再完整求解，最后把每一步对应回规则或公式。
- 涉及 s 平面/收敛域、波形频谱、系统框图、判别流程等必须画图的地方，生成带标注、图号、图题和正文引用的解释图。
- 必须记住的最终结论式、判别式用“必记”标出，并在 Word 中以粗体显示。
- 公式输出为 Word 原生 OMML，可在 Word 中继续编辑；支持标题、段落、列表、引用块、表格、代码块、图片、图注。

行文规则：不写“本节内容非常重要”之类的套话；每个段落要有信息增量；每个关键公式必须写清来源、条件和中间步骤。

## 在 DeepSeek Harness 中安装

在 DSH 的 **插件** 页选择 **添加插件**，指向本仓库目录即可。安装后可以直接用 `/textbook-notes` 调用技能，或上传教材后说“用教材精讲总结第 X 节”。

DSH 侧依赖：

- DSH `0.3.0-rc.1` 或更高版本；
- DSH 自带的 Python 运行时（需要 `python-docx`、`pypdf`、`Pillow`）；
- OfficeKit 用于把扫描版 PDF 的页面渲染成模型可读的图像。

DSH 工具：

| 工具 | 用途 |
|---|---|
| `textbook_pdf` | 读取页数、书签目录和逐页文字，按页报告 `chars` |
| `textbook_pdf_render` | 渲染扫描页/图片页，供模型查看 |
| `textbook_figure` | 绘制 s 平面、流程图、波形频谱等解释图 |
| `textbook_docx` | 把带 LaTeX 公式的 Markdown 转为 Word |

## 在 OpenAI Codex 中安装

把本仓库作为 Codex 市场添加，然后安装插件：

```bash
codex plugin marketplace add tlz111/textbook-notes
codex plugin add textbook-notes@textbook-notes
```

安装后可在对话中用 `$textbook-notes` 调用，或直接说“用教材精讲总结第 4.13 节”。

Codex 侧依赖：

- Python 运行时，需要 `python-docx`、`pypdf`、`Pillow`（见 `codex-plugin/requirements.txt`）。优先使用 Codex 自带运行时，参见 `documents` 技能的环境说明或 `load_workspace_dependencies`。
- 建议启用 Codex 内置的 `pdf` 和 `documents` 插件：前者用 Poppler 渲染扫描页，后者渲染并检查生成的 Word 文档。
- 本插件通过 Codex Agent Skill 调用同目录下的 Python 脚本，不依赖 DSH 工具。

Codex 技能位于 `codex-plugin/skills/textbook-notes/SKILL.md`，脚本位于 `codex-plugin/skills/textbook-notes/scripts/`。运行时会提示模型先查 PDF 页数/书签，按页读全文，必要时渲染扫描页，再画图、写 Markdown、生成并逐页检查 Word。

## 仓库结构

```text
.agents/plugins/marketplace.json              Codex 市场清单
codex-plugin/                                 Codex 插件根目录
  .codex-plugin/plugin.json                   Codex 插件清单
  assets/                                     Codex 图标
  requirements.txt                            Codex 侧 Python 依赖
  skills/textbook-notes/SKILL.md              Codex 技能
  skills/textbook-notes/agents/openai.yaml    技能界面元数据
  skills/textbook-notes/scripts/              两个入口共用的 Python 转换脚本
package.json                                  DSH bundle 清单
index.js                                      DSH 工具注册
cordis.patch.yml                              DSH bundle patch
locale/                                       DSH 插件标题与说明
skill/textbook-notes.md                       DSH 技能
```

## 限制

- 只处理用户指定的章节范围；不会替用户读完整本书。
- 扫描页的识别质量取决于扫描清晰度，需要逐页渲染查看；混合型 PDF 会按页报告并渲染空白页。
- Word 公式转换覆盖常用 LaTeX 数学结构；不支持 TikZ、自定义宏、批注或修订。遇到无法转换的公式时会保留近似写法并在结果的 `warnings` 中报告。
- 图内文字的大小随画布宽度和最终插入宽度变化。三栏图建议用 1400px 左右，单栏图用 1200px 左右。

## License

MIT
