# 直接查看 JSON 记录

[English](../en/records.md) · [中文主页](../../README.md) · [怎么看报告](reporting.md) · [收发 JSON 消息](messages.md)

**收据写着通过，文件就真的交付了吗？** 收据只能告诉你当时准备导出哪些文件。要看目标目录里现在有什么，请[核对交付记录](reconcile.md)。

查旧文件，用 `records` 生成带说明的阅读副本（`yanji-record-view/1`）。要把任务交给 Agent、接收工具的回复或核对回复到底对应哪次请求，请用[公共消息格式](messages.md)（`yanji-message/1`）。

跑完[转账演示](getting-started.md)后，可以分别打开整次演示的记录和导出收据。

```console
yanji records --input demo-run/summary.json --lang zh
yanji records --input demo-run/delivery/receipt.json --lang zh
```

`records` 只读你指定的 JSON 文件，给常用字段加说明，列出原始内容。它不运行检查，不打开记录中引用的其他文件，也不改写原件。改用 `--lang en` 可以切换说明语言。原始文字、数值和检查结果保持不变。

## 怎么读

[打开实际的 JSON](../../results/language-review/2026-12-12/zh/e04-source.json) · [查看阅读副本的格式](../record-view.schema.json) · [同一次交付的对账报告](../../results/language-review/2026-12-12/zh/e04.txt)

这份原始报告写着 **未通过**。它列出 9 条规则，其中 2 条不符。对账报告写的是 6 项要求，为什么少了 3 项？转账合同有 4 项转账要求和 2 项实验前提。验迹还查了 3 件事，分别是工具是否执行完毕、请求编号是否对应、验收轮次是否对应。两边记录的失败都是重复扣款和收款失败后没有退回扣款。

先看 `description`，确认这是要求、检查结果还是收据。再看 `result` 和 `missing`。想查细节，直接在 `original` 里找对应字段。

| 字段 | 可以查什么 |
| --- | --- |
| `schema_version` | 这份阅读格式的版本，当前是 `yanji-record-view/1`。原记录自己的版本另列在 `source.record_version`。 |
| `record_type`、`description`、`language` | 记录的种类、这份记录说明什么、说明所用的语言。 |
| `source` | 读的是哪个文件，记录自己写了什么来源。仅凭文件名和来源字段无法确认真伪。 |
| `identifiers` | 文件中写明的任务、检查轮次、交付编号或文件摘要。请求里的编号另放在 `request` 下，方便比对。 |
| `timestamps` | 文件中写明的时间。收据的创建时间和里面那份请求的创建时间分开列。 |
| `result` | 这份记录里写明的结果。看验收报告时，可以把 `checks` 里的逐项结果和总结果对照。演示中的修复前后两次结果分别列在 `runs` 里。 |
| `missing` | `absent_fields` 列出这种格式通常有、这次没写的主要字段。原记录提到的缺失证据见 `missing_evidence`，还没得出结论的检查见 `unresolved`。 |
| `field_notes` | 对照原件阅读时可用的字段说明。 |
| `original` | 读到的完整 JSON 值，保留原有字段名、数值和文字。检查文件是否改过，要用原文件核对摘要或签名。 |

没有识别出格式时，`record_type` 是 `unknown`。即使原文里有 `PASS`，这里也不会把它当作验收结果。没写、写了 `null`、写了 `false` 和写了空列表都有区别。没列出缺项，也不能说明材料已经齐全。

同一份记录切换语言时，只改 `language`、`description` 和 `field_notes`。给软件用的命令仍然输出原来的字段。需要按同一顺序看合同、Agent 回复、检查工具记录、验收报告或交付收据时，都用 `yanji records --input 文件名`。它只生成阅读副本，不能用来替换原件。

## 文件改过吗？为什么哈希相符，结果却对不上？

验迹用 SHA-256 给文件或一组数据算出一个摘要，叫作哈希。复查时再算一次，和之前保存的值比较。**比较哈希时，要先弄清它对应哪份记录，在哪一步保存。**

| 查什么 | 之前的值存在哪 | 复查时比较什么 |
| --- | --- | --- |
| 任务历史 | `events/` 中每条记录的 `previous_sha256` | 上一条记录的 JSON 内容和这条记录引用的摘要。第一条没有前一条。编号只在同一任务内排序。 |
| 合同和验收材料 | 任务历史中的合同摘要、每轮的请求、收据和文件清单 | 当时的合同、检查工具、程序副本和原始材料。换了要求要按对应版本查。 |
| 交付前的两份结果 | `DELIVERY_FINISHED` 里的 `source_sha256` 和 `received_sha256` | 分别重算同一交付目录下 `source/acceptance-report.json` 和 `received.json` 的文件哈希。两份文件格式不同，还要单独比较结果。 |
| 交付消息 | 新交付记录 `DELIVERY_FINISHED` 里的 `message_sha256` | 它按每个消息文件的原始字节计算。消息里的 `sha256` 则按[约定写法](messages.md)计算内容摘要，两种值不能直接比较。 |
| 实际导出的程序 | 验收请求和交付收据里的程序摘要 | 用 `reconcile --delivery` 指定原目录，重新读取 `artifact/` 的内容和文件清单。收据也要单独核对。 |

合同和历史事件按统一的 JSON 写法计算摘要，空格和键的排列不影响结果。原始文件按字节计算，重新排版就可能改变摘要。因此 `records` 只生成阅读用的副本。核对哈希请用原件。

在[交付实验 E04](../../results/language-review/2026-12-12/README.zh-CN.md)里，两份文件的哈希都和交付结束时保存的值相符。但验迹写的是 FAIL，交付端收到的是 PASS。改动发生在两次记录之间。仅凭这两份文件，看不出谁做的、为什么做。

**本机的限制**。两份结果在不同位置写下，结束时由同一个宿主记录摘要。能改写整个目录的账户也可能重算摘要或删掉末尾记录。要防这种情况，部署方需要在 Agent 无法改写的位置另外留存原件、最新的记录编号和摘要，让核对方只能读。厂商提供的记录还需说明由谁采集、能看到哪些操作、何时停止。当前本机报告无法证明这些权限已经生效。

## 容易看错的几处

- `acceptance_report` 里的 `verdict` 是验迹报告写下的结果。`delivery_input` 里的 `m_verdict` 是交付系统记下的接收结果。看见两者不同，就分别保留两份记录。仅凭差异还不知道哪里出了问题。
- `reconciliation` 是对账报告。`result.findings` 列出核对时发现的问题，`result.limits` 说明还有哪些情况没查清。即使没有发现差异，也不代表程序验收通过或允许交付。
- `coverage.complete` 为 `true` 表示每项要求都有明确结果，其中可能有失败项。
- 来源写着 `yanji-observer/1` 时，`captured_at` 沿用请求的创建时间。要知道实际在什么时候观察到结果，得另外查。
- 任务里的 `sequence` 只给这项任务中的事件排序，不能用它比较两个系统里的事件先后。
- 排查原因通过，程序可能仍有问题。演示中的结论只适用于这次实验。
