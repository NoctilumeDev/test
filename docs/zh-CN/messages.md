# 用同一种 JSON 交接任务和结果

[English](../en/messages.md) · [中文主页](../../README.md) · [查看已有记录](records.md) · [使用说明](product.md) · [完整格式](../message-v1.schema.json)

**剩 1 张票，却订出了 2 张。扣了几笔钱？还不知道。** 订票记录能答第一个问题，付款记录缺了，不能把付款笔数写成 0。

人、Agent 和检查工具都能直接读同一份消息。先看谁报告了什么，再看它对应哪次请求、有哪些依据、还缺什么。换语言只换说明，原话、数字和结果都保留。

## 先看一问一答

打开[检查请求](../../examples/messages/request.json)和[检查工具的回复](../../examples/messages/observation.json)。这是虚构的票务例子，版本、合同和工具摘要都用示例文字计算，没有连接售票系统。

| 回复中的字段 | 能读出什么 |
| --- | --- |
| `data.facts.tickets_available_before` 和 `tickets_reserved` | 开始时剩 1 张，实际订出 2 张。 |
| `tickets_released` 为 `0` | 退回了 0 张，确实查过。 |
| `within_capacity` 为 `false`，对应的 `fact_validity` 为 `true` | 票数超过了上限。检查工具把这个结果标为可用。 |
| `payment_count` 为 `null`，对应的 `fact_validity` 为 `false` | 付款笔数未知。`missing` 列出了缺少的付款记录。 |
| `execution_complete` 为 `false` | 检查没做全。已查到的订票问题仍在。 |

[安装验迹](getting-started.md)后，在仓库目录运行下面两条命令。第一条检查请求，第二条拿这次请求核对回复。

```console
yanji message --input examples/messages/request.json --human --lang zh
yanji message --input examples/messages/observation.json --parent examples/messages/request.json --human --lang zh
```

**消息核对通过，只说明格式、内容摘要和这次问答能对上。** 它不能证明谁发的、票务系统真发生过这件事，或程序已经验收通过。这个示例没有附原始凭据。

如果只是想看旧收据每个字段是什么意思，用 [`yanji records`](records.md)。阅读副本供人查看。这里的 `yanji-message/1` 用于实际收发，原来的文件和接口仍可保留。

## 先看这件事，再找它的依据

每份消息都要写齐下表中的字段。允许填 `null` 的位置也要保留字段。不认识的版本或事件应先查清含义，不能猜成“通过”。

| 字段 | 怎么填 |
| --- | --- |
| `schema_version`、`kind`、`event`、`source` | 格式固定为 `yanji-message/1`。下表列出每个事件所属的类别和报告方。`source` 只写角色，不能证明身份。 |
| `task_id`、`object_id`、`run_id` | 哪个任务，查哪个对象，这次的编号。验收时用合同编号标明对象，用检查轮次区分复验。提案和每次交付也各有编号。 |
| `version`、`contract_sha256` | 程序版本和合同各自的摘要。检查请求、工具回复、汇总观察和裁决必须写明版本，其他事件允许 `version` 为 `null`。只有对账消息允许合同摘要为 `null`。 |
| `recorded_at` | 写下这条消息的时间。用 UTC，如 `2026-12-12T08:00:01Z`。可带 1 至 6 位小数，也可用 `+00:00` 结尾。请求创建时间另记在 `data.created_at`，两个时间都不能代替实际观察时间。 |
| `reply_to` | 回复填原消息的 `sha256`。其他消息填 `null`。 |
| `data` | 本次事件的内容。业务字段放在约定的位置，如检查工具的 `facts`。不要在外层随意加字段。 |
| `missing` | 缺什么就写什么，逐项列出，不重复。空列表只表示没有列出缺项。 |
| `evidence` | 原件清单。每项写相对路径 `path` 和对应文件的 `sha256`。没有附件时填 `[]`。 |
| `sha256` | 这条消息的内容摘要。所有摘要都用 64 位小写十六进制。 |

## 哪一方可以说什么

同一件事可以有多份记录。例如，验迹发出“未通过”，交付端却收到“通过”。两份都要留，不能让后一份覆盖前一份。

| `event` | `kind` / `source` | `data` 里写什么 |
| --- | --- | --- |
| `draft` | `contract` / `author` | 原话 `intent`、合同草案 `contract` 和背景 `context`。 |
| `confirmation` | `authorization` / `operator` | 回复 `draft`，`decision` 固定为 `confirm_draft`。草案不能有待答问题，双方不能列有缺项。确认草案不授予执行或交付权限。 |
| `requirements` | `contract` / `host` | 本轮要检查的完整 `contract`。 |
| `revision_authorization` | `authorization` / `operator` | `authorization` 保存修改要求的批准记录。`run_id` 对应提案编号，实际修改时仍要核对签名与有效期。 |
| `assignment` | `contract` / `host` | `order` 给出任务编号、合同和工作要求。 |
| `agent_reply` | `claim` / `agent` | 回复 `assignment`。`action` 可填 `candidate` 请求验收，填 `ask` 并列出 `questions`，或填 `blocked` 并说明 `reason`。请求验收时不能有缺项，Agent 不能自报通过。 |
| `check_request` | `action` / `host` | 请求检查哪一项 `check_id`、工具摘要 `tools_sha256`、请求创建时间 `created_at`。发出请求还不能说明检查跑过了。 |
| `observation` | `observation` / `checker` | 回复 `check_request`，写明 `check_id`、`facts`、`fact_validity`、`execution_complete` 和原件路径 `raw_evidence`。 |
| `findings` | `observation` / `host` | 同样回复 `check_request`。用 `check_id` 和 `observation` 保存任务系统记下的检查结果。 |
| `verdict` | `verdict` / `yanji` | 验收结论 `verdict`、执行状态 `execution_status`、逐项结果 `rule_results`。四种结论见[报告说明](reporting.md)。 |
| `received` | `observation` / `delivery` | 交付端收到的检查编号 `attempt_id`、结论 `m_verdict`、执行状态 `execution_status`、能否交付 `delivery_eligible` 和原因 `reasons`。 |
| `export` | `action` / `delivery` | `attempt_id`、`status`、是否导出 `published`、目标位置 `destination` 和收据摘要 `receipt_sha256`。现在目录里有什么，要另外查。 |
| `reconciliation` | `observation` / `reconciler` | `report` 保存只读对账结果。人决定怎么处理，报告不批准或阻止交付。 |

表中列的是能表达哪些事。消息格式本身不会执行这些动作，也不会替你找人确认草案。

## 让程序直接收发

在[外部命令配置](product.md)中，给 Agent 的配置文件或检查工具的 `adapter` 对象加上 `"protocol": "yanji-message/1"`，与 `argv` 放在同一层。没有选用这个格式的工具继续使用原接口。

1. 从标准输入或 `{request}` 读取消息。先核对事件类型、任务和版本。Agent 收 `assignment`，检查工具收 `check_request`。
2. 按上表回复，把整份消息写入 `{response}`。每个事实都必须有同名的布尔标记。只要列有缺项，或有事实标为不可用，`execution_complete` 就必须为 `false`。观察到失败时照实填写。检查工具把原件放在 `{output}` 下。`request.json`、`response.json` 和 `process/` 留给命令接口。
3. 收件方用自己保存的请求核对回复。`reply_to` 必须对应原请求的摘要。任务、对象、版本、合同摘要、轮次以及检查编号都要对得上。另查该请求是否仍有效、是否已处理。旧请求和旧回复即使彼此匹配，也不能拿来顶替新一轮检查。

接入这个格式的 Agent 每次回复后，可以查 `AGENT_RESPONSE` 记录中的 `response.message`。`request_sha256` 和 `response_sha256` 分别对应请求和有效回复的内容摘要。没有收到有效回复时，后一个值为 `null`。

验收记录目录的 `messages/` 保存本轮要求、检查请求、检查记录和裁决。每次交付另有自己的 `messages/`，可分别查验迹的裁决、交付端收到的结果和导出记录。没有生成某项记录时，要保留这个疑问。

跑过[转账演示](getting-started.md)后，可以用同一格式把对账报告传给另一个程序。

```console
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --message --lang zh
```

要把修改合同的签名授权保存成公共消息，在[使用说明](product.md)的 `authorize-revision` 命令中加 `--message`。`revise` 仍会检查签名和提案。

## 自己生成或核对摘要

[JSON Schema](../message-v1.schema.json)说明字段和类型。还要算摘要、核对原请求，并按任务要求查原件。[参考代码](../../src/yanji/exchange.py)提供 `make`、`reply` 和 `validate`。

1. 读取 UTF-8 JSON。拒绝重复键、无效字符和非有限数值。只去掉最外层 `sha256`，保留附件和其他对象里的同名字段。
2. 所有对象按键的 Unicode 码点排序，数组不换序。按下面的 Python 写法生成 UTF-8 字节，不加空格、换行或字节序标记。其他语言还要对齐数字和转义写法，可用本页两份示例对照。
3. 对这些字节计算 SHA-256。下面的函数接收已读入并排除重复键的消息。

```python
import hashlib
import json

def message_digest(message):
    body = {key: value for key, value in message.items() if key != "sha256"}
    raw = json.dumps(body, ensure_ascii=False, allow_nan=False,
                     sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
```

附件路径从约定的记录目录算起，用 `/` 分隔，不用绝对路径、盘符、反斜线、空段、`.`、`..` 或重复路径。工具回复附了文件摘要时，路径必须与 `raw_evidence` 一致。即使回复的 `evidence` 为空，验迹运行外部检查命令时也会对 `raw_evidence` 列出的文件计算摘要。按原始文件的字节算附件摘要，重新排版也可能改变它。单独检查消息不会替你打开附件。

保留原始消息、文件和可信的摘要副本。能同时改写文件和摘要的人也能重新计算摘要。要独立复核，得把副本保存在执行 Agent 无权改写的地方。[查看本机记录的限制](records.md)。
