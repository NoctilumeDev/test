# 验迹

验迹按你和 Agent 约定的要求检查程序。你可以直接看到哪些要求做到了、哪些没做到、还有哪些暂时判断不了。

[English](README.en.md) · [开始使用](docs/zh-CN/getting-started.md) · [怎么看报告](docs/zh-CN/reporting.md) · [核对交付记录](docs/zh-CN/reconcile.md) · [查看 JSON](docs/zh-CN/records.md) · [收发 JSON 消息](docs/zh-CN/messages.md) · [使用说明](docs/zh-CN/product.md)

[**打开交互版**](https://noctilumedev.github.io/test/#zh1) · [直接看总图](https://noctilumedev.github.io/test/#zh9) · [逐页看九张截图](#九张分步图) · [English](https://noctilumedev.github.io/test/#en1)

[![人可以直接听 Agent 汇报、看验收和对账报告，也能绕过它们查原件。](docs/architecture/yanji-zh-CN.png)](https://noctilumedev.github.io/test/#zh9)

[高清原图](docs/architecture/yanji-zh-CN.png) · [可放大的矢量图](docs/architecture/yanji-zh-CN.svg) · [离线网页](docs/architecture/yanji-architecture.html)。图里的 39 项检查和退款规则是例子。

**本来只转 125，付款方却少了 250。** 另一次测试里，付款方少了 125，收款方一分没收到。验迹在本机转账示例里发现了这两个问题。换上修复版，再按原来的要求检查，结果通过了。[查看实际报告和记录](results/language-review/2026-12-12/README.zh-CN.md)。

你和 Agent 可以一起写清验收要求。你决定要做成什么、允许做什么。Agent 负责编写和修改程序。检查工具运行程序，记录发生了什么。验迹按事先约定的要求逐项判断，保留每次检查的结果。

## 怎么核实 Agent 做了什么

从左边最小的 AI 圆圈开始看。Harness 帮 Agent 调用工具。按图中的设计，Harness 和云端沙箱各自把记录直接交给验迹。你可以听 Agent 解释，分别看验收报告和对账报告，也可以自己查原件。

你可以在本机运行检查、保留每次结果、导出文件和[核对交付记录](docs/zh-CN/reconcile.md)。对账只报告差异，由你决定怎么处理。

看两次故障实验，区别就很清楚。一次是[验收没通过，程序却导出了](results/language-review/2026-12-12/zh/e04.txt)。另一次是[验收通过了，导出目录里的文件却跟验过的不同](results/language-review/2026-12-12/zh/e13.txt)。

**还有哪些没做？** 工具调用和沙箱运行的独立记录需要厂商提供并保护。当前版本提供中英文报告，尚未实现双向语言编译器。

## 先跑一次

需要 Python 3.10 或更高版本。在仓库目录里执行下面的命令。请给演示指定一个新目录。

```console
python -m pip install .
yanji --lang zh --human demo --output demo-run
yanji explain --lang zh --input demo-run/summary.json
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang zh
```

演示先用 SQLite 检查有问题的程序，再由脚本换上示例自带的修复版。验迹重新检查，通过后把文件导出到 `demo-run/delivery/artifact`。全程没有调用 AI 模型。最后一条命令把实际导出的文件与保存的记录进行核对。省略 `--delivery` 时，只核对任务内部的记录。想分步操作，可以看[开始使用](docs/zh-CN/getting-started.md)。

帮助和报告默认用中文，也可以指定 `--lang zh`。多数命令默认输出 JSON，加 `--human` 看报告，加 `--human --details` 看逐项结果。`explain` 默认显示已有报告，不重跑实验。

想看带字段说明的 JSON，运行 `yanji records --input demo-run/delivery/receipt.json --lang zh`。[查看 JSON](docs/zh-CN/records.md) 时可以对照字段说明和原始内容。

要让另一个 Agent 或检查工具接手，先看[一份请求和它的回复](docs/zh-CN/messages.md)。人和程序都能用同一份 JSON 核对查了什么、结果怎样、还缺什么。

## 做过哪些实验

转账实验每次都从付款方余额 1000、收款方余额 0 开始，每笔转 125。验迹检查了正常转账、两个进程处理同一业务号、转账成功后丢失确认再重试，以及收款时数据库出错四种情况。修复版把查重、双方余额变动和流水写入放进同一次事务，并要求业务号唯一。

| 实验 | 实际检查了什么 | 结果适用于哪里 |
| --- | --- | --- |
| 分布式转账 | 收款入账后断开响应，重启付款服务再重试。还检查了中途重复收款、后来补偿成正确余额的情况。 | 本机两个服务，各自使用独立数据库，通过真实网络连接通信。只检查指定的故障时点。 |
| 编译器 | 用 GCC 运行优化前后的程序，分别与独立解释器的结果比较。 | 五个无符号 8 位表达式，共 1280 种输入组合。没有测量性能提升。 |
| 操作系统 | 检查子进程能否改动父进程的内存，能否写入只读页。 | 一个子进程、一页内存和记录中的 Linux 内核。 |

[实验说明](docs/zh-CN/examples/index.md)介绍了各组实验中有问题的程序、修复版和适用范围。以往的失败都有记录，包括验收工具曾经错误放行的情况。

想单独看看怎样排查重复入账，可以在新目录运行 `yanji --lang zh --human method-demo --output controlled-run`。示例比较同一请求送达一次和两次的结果，再用五种反例检查实验或记录出错时会怎样。**原因排查通过，说明这次实验的证据支持给出的解释。示例程序仍有这个问题。**

## 看结果时要注意什么

验迹 0.4 在命令行运行。导出前，它会核对当前文件，用保存的证据重新计算验收结果。验迹只控制本地导出。发布到生产环境仍由你的发布系统管理。运行工具的人需要保护任务记录、检查工具和发布凭据。拥有相同文件权限的进程可能改写这些内容。内置实验使用已审阅的程序，外部命令由操作者指定。验迹没有隔离恶意代码的沙箱。

文件哈希可以帮助发现改动。检查方法是否可靠、要求是否写全，还得分别确认。编译器实验记录了 GCC 驱动程序的身份，没有单独核对它调用的每个内部工具。验迹本身只用 Python 标准库，部分实验还需要 GCC 或 Linux。

[报告规范 2.0 重写稿](docs/SEMANTICS_REVIEW_v2.0_REWRITE.md)说明了设计和使用限制。我们还没测过验迹能帮人节省多少审查时间。

<details>
<summary>开发者参考 · 目录、上游来源和单项实验命令</summary>

| 目录 | 内容 |
| --- | --- |
| `src/yanji/` | 任务、文件副本、检查工具、可选的 Agent 修复流程、反馈和导出 |
| `src/veritrail/` | 从上游固定版本提取的验收代码 M 及其依赖，原始文件保持不变 |
| `contracts/` | 各实验的要求、范围和前提 |
| `src/testlab/` | 运行程序、模拟故障、读取实际状态和调用 M 的工具 |
| `experiments/` | 有问题的程序、修复版和专门检查验收漏洞的例子 |
| `tests/` | 上游测试，以及本仓库的实验和导出检查 |

上游来源为 [VeriTrail `227cc93`](https://github.com/NoctilumeDev/VeriTrail/tree/227cc93f06d0f02eb00f4651c9168592a1141ff6)。这里只提取了验收相关代码，没有搬入上游命令行、浏览器工具、R1 内部运行流程或前端。详见[文件清单](UPSTREAM.json)、[沿用的 R1 规则](R1_REUSE.zh-CN.md)、[许可证](LICENSE)和[版权声明](NOTICE)。

用 `testlab` 单独运行实验。下面第一次检查按预期会失败，退出码为 1。修复版应通过，退出码为 0。

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install .
.venv/Scripts/python -I -m testlab --lang zh --human run --candidate experiments/ledger/candidate.py --contract contracts/ledger-v1.json --output runs/buggy
.venv/Scripts/python -I -m testlab --lang zh --human run --candidate experiments/ledger/candidate_fixed.py --contract contracts/ledger-v1.json --output runs/fixed
.venv/Scripts/python -I -m testlab --lang zh --human check --candidate experiments/ledger/candidate_fixed.py --contract contracts/ledger-v1.json --output runs/fixed
python scripts/test_all.py
```

`testlab` 返回 0 表示满足本地导出条件，1 表示条件未满足，2 表示命令或输入有误。工具不会自动部署。[验迹命令](docs/zh-CN/product.md)的退出码与它不同。

Linux 上安装 GCC 后，使用 `.venv/bin/python`。运行 `.venv/bin/python -I scripts/run_domains.py --output runs/cross-domain` 可执行另外三组实验。也可用 `--domains distributed compiler` 指定要跑的实验。每次运行都要使用新目录。目录里保留程序副本、计划、进程记录、数据库、观察结果、M 报告和执行收据。内存实验需使用 Linux 或 WSL，在原生 Windows 上只能得到 PENDING。缺少 GCC 也不能通过。

另可查阅[历史实验记录](docs/zh-CN/examples/history.md)、[0.3 工作记录](PRODUCT_PLAN.md)、[0.4 计划](docs/METHOD_CONTROLS_PLAN.md)。

</details>

[写作指南](docs/LANGUAGE.zh-CN.md) · [维护者须知](AGENTS.zh-CN.md)

## 九张分步图

点图片看高清原图，点每页标题进入对应的交互页面。

### [1 · AI](https://noctilumedev.github.io/test/#zh1)  AI 说做完了，怎么核实？

[![AI · AI 说做完了，怎么核实？](docs/architecture/zh-CN/01.png)](docs/architecture/zh-CN/01.png)

### [2 · Harness](https://noctilumedev.github.io/test/#zh2)  谁允许 AI 调工具？

[![Harness · 谁允许 AI 调工具？](docs/architecture/zh-CN/02.png)](docs/architecture/zh-CN/02.png)

### [3 · Agent](https://noctilumedev.github.io/test/#zh3)  AI 和 Harness 怎么配合？

[![Agent · AI 和 Harness 怎么配合？](docs/architecture/zh-CN/03.png)](docs/architecture/zh-CN/03.png)

### [4 · 云端沙箱](https://noctilumedev.github.io/test/#zh4)  实际运行了什么，改了什么？

[![云端沙箱 · 实际运行了什么，改了什么？](docs/architecture/zh-CN/04.png)](docs/architecture/zh-CN/04.png)

### [5 · 证据与验收](https://noctilumedev.github.io/test/#zh5)  哪些检查通过了，哪些还没做？

[![证据与验收 · 哪些检查通过了，哪些还没做？](docs/architecture/zh-CN/05.png)](docs/architecture/zh-CN/05.png)

### [6 · 实际交付](https://noctilumedev.github.io/test/#zh6)  交付的是验过的版本吗？

[![实际交付 · 交付的是验过的版本吗？](docs/architecture/zh-CN/06.png)](docs/architecture/zh-CN/06.png)

### [7 · 全局对账](https://noctilumedev.github.io/test/#zh7)  两边的验收结果对不上怎么办？

[![全局对账 · 两边的验收结果对不上怎么办？](docs/architecture/zh-CN/07.png)](docs/architecture/zh-CN/07.png)

### [8 · 双向语言](https://noctilumedev.github.io/test/#zh8)  怎样说清要求、看懂结果？

[![双向语言 · 怎样说清要求、看懂结果？](docs/architecture/zh-CN/08.png)](docs/architecture/zh-CN/08.png)

### [9 · 总图](https://noctilumedev.github.io/test/#zh9)  看报告、听解释、查原件

[![总图 · 看报告、听解释、查原件](docs/architecture/zh-CN/09.png)](docs/architecture/zh-CN/09.png)
