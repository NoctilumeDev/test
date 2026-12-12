# 验迹 0.4 使用手册

[中文首页](../../README.md) · [快速上手](getting-started.md) · [怎么看报告](reporting.md) · [核对交付](reconcile.md) · [实验和记录](examples/index.md) · [English](../en/product.md)

用 `yanji` 可以在命令行里创建任务、检查程序、查看结果和导出文件。你决定要满足哪些要求、允许哪些操作。Agent 可以根据检查结果修改文件，再交给验迹复查。每轮结果都会保留。你也可以自己改文件，不需要特定厂商的 Agent 或模型账号。

0.4 版可以用对照实验排查故障，也可以指定谁有权批准修改验收要求。哪些需求可能漏写了，仍要由人检查。发布到生产环境需要另行授权。

## 先运行演示

安装 Python 3.10 或更高版本后，在仓库根目录运行下面两条命令。请使用还不存在的输出目录。

```console
python -m pip install .
yanji --human demo --output demo-run
```

演示先检查有问题的 SQLite 转账程序，保留失败记录。脚本模拟 Agent 修复程序后，验迹重新运行数据库、并发和故障实验。检查通过后，文件会导出到 `demo-run/delivery/artifact`。演示没有调用真实 AI 模型，也没有测量能节省多少人工时间。

用 `explain` 查看已有报告，不会重新验收。它默认显示简报，加 `--details` 可查看逐项记录。

```console
yanji explain --input demo-run/summary.json
yanji explain --input demo-run/delivery/receipt.json
yanji explain --input demo-run/summary.json --details
yanji --lang zh --help
```

`--input` 只读取你指定的报告。需要对照验收要求时，可加 `--contract` 指定与报告匹配的合同文件。要核对一次检查的原始记录，请用 `yanji explain --attempt DIR --details`，把 `DIR` 换成那一轮的目录。两种读法都不会重跑实验。

帮助和报告默认用中文，也可以用 `--lang en` 切换到英文，或用 `--lang zh` 切回中文。除 `explain` 外，其他命令默认输出 JSON，已有脚本可继续读取原字段。多数命令加 `--human` 可看文字报告，再加 `--details` 可展开详情。`records` 始终显示[带字段说明的 JSON](records.md)。

## 一步步运行自己的任务

下面以本机转账为例。`example/workspace` 放待查程序，`host` 保存各轮记录。

```console
yanji --human sample --domain ledger --output example
yanji --human --store host init --task payment --contract example/contract.json --workspace example/workspace
yanji --human --store host work-order --task payment
yanji --human --store host verify --task payment
yanji --human --store host status --task payment
```

第一轮会发现两个问题。同一笔转账扣了两次。收款失败时，之前的扣款也没有退回。检查命令会返回 2，仍可继续查看记录。`host/payment/attempts/` 下每个子目录保存一轮检查，可用上面的 `--attempt` 打开。

你可以让 Agent 修改 `example/workspace`。如果只想试跑，下面这条命令会用修好的样例覆盖该目录里的 `candidate.py`。如果已经自己改了程序，请跳过这条命令。

```console
python -c "from shutil import copyfile; copyfile('example/fixed/candidate.py', 'example/workspace/candidate.py')"
```

修好后重新检查。满足要求后，再导出这次验过的文件。

```console
yanji --human --store host verify --task payment
yanji --human --store host status --task payment
yanji --human --store host deliver --task payment --output release
yanji --store host reconcile --task payment --delivery release --human --lang zh
```

`deliver` 会用保存的检查记录重新计算验收结果，并核对当前文件与上次验过的副本。它不会重新运行实验，也不会覆盖已有的导出目录。如果文件变了，请先运行 `verify` 重新验收。

请把待查文件放在单独的目录里，里面不能有 `.git` 或链接。这个目录和任务记录目录不能互相包含。验迹会保存整个目录，包括所有文件、子目录和空目录。

<details>
<summary>自动化：JSON 输出与退出码</summary>

原有命令默认输出 JSON，字段保持兼容。`status` 返回 0 只表示查询成功。要判断当前能否导出，请读取 `delivery_eligible`。

`verify` 和 `run` 正常返回结果时，满足导出条件的退出码为 0，未满足为 2。缺少命令参数也会返回 2，请结合错误提示判断。程序捕获到输入或文件读取异常时返回 1，中断时返回 130。旧 `testlab` 接口中，0 表示可以导出，1 表示未达到要求，2 表示运行出错。

</details>

## 核对交付

[对账报告](reconcile.md)核对同一任务保存的各次记录。加上 `--delivery release` 还能检查导出目录。多次导出时，每个目录各用一次 `--delivery`。省略它就只核对任务内部的记录。`reconcile` 返回 0 表示成功生成了报告。即使两份记录对不上，它也会返回 0。对账只报告差异，不会批准、拦截交付或改写验收结果。

## 验收要求写在哪里

验收要求保存在 `contract.json`。人和 Agent 可以一起写。先回答四个问题。

- 要完成什么，适用于哪些文件和场景。
- 哪些条件必须满足，哪些内容不在本次范围内。
- 用什么工具实际检查，怎样认定满足要求。
- 还有哪些问题没有说清。

工具能检查文件格式和引用是否正确，不能只凭格式正确就证明人的要求已经写全。尚未解决的问题会阻止验收开始。单纯“没有违反规则”也不够，还要检查要求的工作是否真的做成。

修改要求按下文的批准流程处理，不能为了让结果通过而静默删项。普通提问可以用 `answer --text ...` 保存回答；若问题已经写进保存的验收要求，仍需通过批准修改来解决。

<details>
<summary>开发者：验收要求的字段与检查表达式</summary>

`sample` 提供完整的 v1 JSON。

| 字段 | 含义 |
| --- | --- |
| `schema_version`, `id`, `version` | 格式版本、合同编号和合同版本号 |
| `goal`, `scope` | 目标和本次范围 |
| `assumptions`, `exclusions`, `controls` | 依赖条件、不包括的内容和实验条件说明 |
| `open_questions` | 尚未解决的问题；非空时不运行验收 |
| `artifact.entrypoint` | 内置检查工具使用的相对入口；整个目录仍会保存和核对 |
| `checks` | 指定的检查工具或保存下来的外部检查包 |
| `obligations` | 事先列出的必查项目，不随结果删减 |

每条要求都要写明 `id`、`kind`、`statement`、`left`、`operator`、`right`。事实引用例如 `{"check":"native","path":"/facts/value"}`。`right` 可为字面量或另一检查的事实。

至少有一项 `invariant` 和一项 `closure`，分别检查不能违反的条件和必须做成的事。所有检查都必须被要求引用。重复、缺失、空清单或指向不存在项目的引用会被拒绝。本版本支持整数、布尔、字符串、数组和对象，不使用浮点判据。

`precondition` 表示验收前必须满足的条件。适配器仍须对每条事实说明是否可用于判断。例如编译器对照程序与独立解释器结果不同，就不能使用依赖这个对照的结果。某个前提缺失，不会自动抹掉其他可靠的失败记录。

初始化时无法保存检查包，任务保留为 `BLOCKED`。已登记修改批准者的任务，可在环境修复后提出修改；无法保存新提案时不切换当前要求。未登记批准者的任务不能用修改要求绕过这项限制。

</details>

## 用对照实验查原因

第一条命令生成样例文件，第二条命令运行实验。

```console
yanji --human method-sample --output controlled-example
yanji --human method-demo --output controlled-run
```

示例运行两轮对照实验。每轮分两组，分别启动同一个 Python 程序，使用独立的 SQLite 数据库。两组的初始余额都是 0，收款金额都是 7，币种都是人民币。每轮只改变同一请求送达的次数。

| 同一请求送达次数 | 最终余额 | 该请求对应的入账记录 |
| --- | --- | --- |
| 一次 | 7 | 1 条 |
| 两次 | 14 | 2 条 |

验迹既要核对余额，也要核对同一请求的入账条数。两轮都符合表中结果，且其他实验条件都满足，才能确认这个程序收到重复通知时会重复入账。

**这次通过的是原因排查。示例程序仍会重复入账。**

演示还故意制造了五种问题，检查验迹能否发现。第一种在增加通知次数的同时换了币种。其余四种分别是没有增加通知次数、跳过了第二轮、漏报了同一请求的入账条数、混入了旧轮次的编号。这五种情况都不能通过诊断。进程记录和数据库会保留，便于复核。

这次实验只比较了事先列出的两种解释。即使排除其中一个，剩下的解释也要有直接证据支持。修复后检查通过，同样不能单凭这一点断定原来的原因。实验条件不符合要求时，原因仍待确认。

<details>
<summary>开发者：实验、诊断和方法状态</summary>

v1 仍可验收，方法报告标为 `metadata-only/1`；它不证明受控实验或原因诊断已经完成。v2 增加 `experiments`、`diagnoses`、`claims`。

| experiment 字段 | 检查什么 |
| --- | --- |
| `binding` | 两组实验用的都是本轮检查的程序版本，记录也属于这一轮 |
| `fixed`, `environment`, `preconditions` | 实际记录是否符合事先写好的值；期望值也可来自本轮 request |
| `intervention` | 实际变化是否为事先选定的变量及其 before / after 值 |
| `repetitions`, `trials` | 必须完成的轮次和两组比较；不能重复使用同一事实路径冒充多轮 |
| `order` | 非空时检查执行次序；为空时不声称次序已经验证 |

diagnosis 列出候选解释、每轮两组的预测及额外直接证据。必须验收的 claim 还要指定能够反驳每个已登记竞争解释的预测。

这些规则使用原 M 计划。method 报告按 M 的逐项结果显示 `SUPPORTED / REFUTED / UNKNOWN / AMBIGUOUS`，不另建验收程序。M 的整体 FAIL 可能表示当前要求没满足，不能把坏实验的数值差异直接说成原因已被反驳；应结合逐项原因和 method 结论。其他可靠的业务失败仍保留。

实际测量和专业解释依赖指定工具。自然语言 `controls` 只是说明，不是可执行证据。

</details>

## 怎样修改验收要求

创建任务时，可以登记负责批准修改的操作者。Agent 先提交提案，列出原要求、新要求和逐项变化；操作者检查并批准具体变化；工具再换用新要求。

删除要求、降低阈值、缩小范围或更换检查工具都算变化，即使编号没有变，也不能直接沿用旧批准。原要求、原失败和修改理由保留。修改后要重新验收，新版通过不能写成旧版也通过。

密钥必须放在候选目录、检查包、任务记录和 Git 仓库之外，也不能写入 Agent 的任务说明。不带 `--revision-key` 创建的任务不允许修改要求，升级软件不会自动给旧任务补一个批准者。

<details>
<summary>操作者：提案、逐项决定和命令</summary>

下面另建一个允许修改要求的任务。请先把命令中的密钥路径改成自己能保护的位置。复制 `example/contract.json` 为 `revised.json`，保留原 `id`，提高 `version`，写入拟修改的要求后再运行第三条命令。

```console
yanji --human operator-keygen --output /operator-private/revision.key
yanji --human --store revision-host init --task revised-payment --contract example/contract.json --workspace example/workspace --revision-key /operator-private/revision.key
yanji --human --store revision-host propose-revision --task revised-payment --contract revised.json --output proposal.json
```

提案保存原要求、新要求、逐项变化、新检查工具的固定副本、当前任务和有效期。同一路径的工具内容变化也列为 `change_authority`。生成提案后再修改原工具目录，不会改变等待批准的副本。

检查 `proposal.json` 后，提供 `decisions.json` 数组。每个变化填写提案给出的确切 `change_id`、`required_action` 对应的动作，以及理由。下面只演示撤销一项要求的写法。

```json
[{"change_id":"从提案复制的确切标识","action":"retire","reason":"这项要求不符合已确认用途；本次撤销，原失败记录保留"}]
```

必须逐项覆盖实际变化，不能用一句“全部同意”代替。实际编号和动作以提案为准。

```console
yanji --human authorize-revision --proposal proposal.json --decisions decisions.json --key /operator-private/revision.key --output authorization.json
yanji --human --store revision-host revise --task revised-payment --proposal-id proposal-实际标识 --authorization authorization.json --key /operator-private/revision.key
```

工具拒绝错误密钥、自报批准、缺少决定、过期、跨任务、旧版本、提案被修改或重复应用等情况。未改变的要求继续保留。旧的 `revise --contract new.json` 入口已关闭。

状态和任务说明中的 `completion_scope=current_frozen_contract_only` 表示结果只对应当前保存的要求；原目标和 `authorized_changes` 仍显示。

</details>

签名可以核对批准记录是否由持有登记密钥的一方签署。操作者和运行验迹的程序共用这把密钥，仅凭签名无法分辨具体是谁签的，也无法确认批准人是否读懂了内容。拥有同一账户全部权限的程序仍可能窃取密钥或改写记录。部署时需要另行保护密钥和生产发布权限。

## 接入专业检查工具

[四组内置实验](examples/index.md)分别检查转账、分布式转账、编译器和操作系统。它们服务于指定样例，不能只换一个文件名就验证任意系统。操作系统实验需要真实 Linux 和 GCC；原生 Windows 上无法完成。

新领域可以接入操作者选择的检查包。检查包和待检查文件分开保存；运行前保存检查包的固定副本，实际执行这份副本。工具要给出测量结果，并说明哪些结果可用。它也应列出可追查的原始材料；当前接口允许材料列表为空，空列表不能说明依据已经保存。

缺测、超时或环境不支持时，应明确报告，不能填一个 `false` 假装已经测出业务失败。可靠的失败结果也要正常保存，由验收程序判断；工具正常退出不等于业务通过。

<details>
<summary>开发者：外部检查包接口</summary>

```json
{
  "id": "native",
  "adapter": {
    "kind": "command",
    "pack": "/absolute/operator-owned/probe",
    "argv": ["{python}", "-I", "{pack}/observe.py", "{candidate}", "{output}", "{response}"],
    "timeout_seconds": 60
  }
}
```

创建或修改任务时，验迹保存一份检查工具。请在 `argv` 中用 `{pack}` 指向这份副本。脚本如果要导入同一目录下的 Python 模块，请加上 `-B`，避免生成缓存文件、改变副本。验迹直接运行命令，不经过 shell。

可用占位符为 `{python}`、`{pack}`、`{candidate}`、`{output}`、`{request}`、`{response}`。检查工具可以从标准输入读取 JSON 请求，也可以通过 `{request}` 读取请求文件。检查器完成后把下面这样的结果写入 `{response}`。示例中的 `actual.txt` 应当保存在输出目录内。

```json
{
  "facts": {"executed": true, "value": 42},
  "fact_validity": {"executed": true, "value": true},
  "execution_complete": true,
  "raw_evidence": ["actual.txt"]
}
```

包括数字在内的每个事实都要标记有效性。发现真实业务问题时，工具正常退出并提交 facts，由 M 判断 FAIL；响应中自写 PASS 不产生通过结果。

宿主保存 stdout、stderr、响应和原始文件，并核对任务、要求、待检查文件和工具身份。外部检查器、它依赖的子工具和环境仍需可信。保存入口脚本不等于保存整台机器；伪造日志也不会因格式正确就变成事实。接入新领域要检查专业判据、测量方法、实验对被测程序的影响和适用范围。M 不替代 GCC、QEMU、数据库或独立参考实现。

</details>

## 让 Agent 自动修改和重试

可以让 Agent 读取 `work-order`，修改工作目录，再运行 `verify`。也可以让宿主调用一个已配置的 Agent 命令，最多运行指定轮数。

流程会在通过、需要人回答、工具无法继续、取消或次数用完时停下。次数用完不是完成，Agent 自己说“做完了”也不是验收通过。通过后仍需用 `deliver` 导出。

<details>
<summary>开发者：Agent 命令接口</summary>

把包装程序的路径换成实际路径，保存为 `agent.json`。

```json
{
  "argv": ["/path/to/agent-wrapper", "{request}", "{response}", "{workspace}"],
  "timeout_seconds": 300
}
```

```console
yanji --human --store host run --task payment --agent agent.json --max-attempts 3
```

包装程序从请求文件或 stdin 读取要求，只修改允许的 workspace，并把下列一种答复写入响应文件。

- `{"action":"candidate"}`：请求检查修改后的文件。
- `{"action":"ask","questions":["这项用途是否包括……？"]}`：等待人回答。
- `{"action":"blocked","reason":"当前缺少……"}`：说明为什么无法继续。

`done` 不是合法响应。`max-attempts` 是本次 run 的最多轮数；timeout 限制每条命令，最长一天。本版本没有跨手动重启的任务累计时限。特定厂商的包装程序仍需单独配置。

</details>

## 怎样读验收结果

先看这次验了什么，再看结果和原因。验迹按以下顺序给出结论。

1. **无法可靠判断（INCONCLUSIVE）。** 材料对不上，规则无法计算，或记录未通过完整性检查。
2. **未通过（FAIL）。** 材料可用，且记录已经证明某项必须满足的要求没有做到，例如同一笔款扣了两次。
3. **证据不够，暂时不能确认是否通过（PENDING）。** 还没有确认失败，但检查没跑完、缺少必要记录，或验收所需的前提还没满足。即使检查已经跑完，也可能缺证。
4. **通过（PASS）。** 本次检查的要求都已满足。

这些结果不直接说明任务已经发布。任务可能仍在等回答或等导出，发布还需要相应权限。

每次尝试都会保存当时的要求、文件、工具、检查记录和逐项结果。导出时重新计算验收结果，并核对当前目录和验过的副本。旧失败、回答、要求修改和导出记录都保留。

导出收据列出了本次验过的文件。收据的 `created_at` 是生成收据的时间，`request.created_at` 是创建检查请求的时间。两者都不能告诉你检查或导出何时完成。

外部程序可以改动工作目录或已经导出的文件。`status` 会核对工作目录。要确认导出的文件现在有没有变化，还得直接检查导出目录。

<details>
<summary>开发者：结果名和保存内容</summary>

四步对应 M 的 `INCONCLUSIVE / FAIL / PENDING / PASS`。报告沿用原程序的判断顺序，不增加另一套规则。任务状态、原因排查结果和导出状态分别保留。

每次检查都会保存请求、合同、工具来源和待验程序的完整副本。还可以查到工具提供的原始材料和观察结果、M 收到的材料、逐项判断、反馈和本轮收据。工具没有记录的过程，验迹无法还原。[按文件名查记录](reporting.md)。

导出时，验迹按保存的要求重新列出检查计划和必查项目，重算结果，核对文件副本，然后写出验过的文件和导出收据。

任务锁只约束本产品的操作，不约束外部编辑器。工作目录变化后，`status` 可将当前目录标为 `STALE`；这个状态不改写原先已导出副本的历史结果。

</details>

## 现在还做不到什么

工具只能控制自己的导出入口。它依赖运行环境、任务存储、指定检查工具和已经确认的验收要求；拥有同一账户全部权限的恶意程序仍可能绕过它。管理超时和子进程不等于隔离恶意代码。真实生产发布仍需保护部署凭据和执行环境。

文件摘要不能证明检查方法正确，实验通过不能证明要求完整或所有未来行为都正确。现有 Linux 和编译器样例也不代表整个操作系统或编译器已经验证。

[报告指南](reporting.md)介绍怎样查看结果、错误提示和原始记录。读者能不能看懂、能节省多少时间，还要按[试读办法](../SEMANTICS_REVIEW_v2.0_REWRITE.md)请未参与编写报告的人试读和评分。
