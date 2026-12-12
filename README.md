# 验迹

[**打开交互版**](https://noctilumedev.github.io/test/#zh1) · [直接看总图](https://noctilumedev.github.io/test/#zh9) · [逐页看九张截图](#九张分步图) · [English](https://noctilumedev.github.io/test/#en1)

[![人可以直接听 Agent 汇报、看验收和对账报告，也能绕过它们查原件。](docs/architecture/yanji-zh-CN.png)](https://noctilumedev.github.io/test/#zh9)

[高清原图](docs/architecture/yanji-zh-CN.png) · [可放大的矢量图](docs/architecture/yanji-zh-CN.svg) · [离线网页](docs/architecture/yanji-architecture.html)。图里的 39 项检查和退款规则是例子。

从 AI 开始，逐步看是谁记录了操作、验迹如何核对、结果怎样直接交给人。云端隔离和模型内部记录由厂商提供。自动起草合同和跨业务解释还没实现。

这是验迹的无前端验收产品与实验仓库。主线是：**人和 Agent 明确要求，Agent 实现并组织实验，验收检查约定是否成立，失败后修复、复验，满足条件才交付验过的产物。**

`yanji` 0.4 把这条主线接成可安装的任务产品，保留原始 M 代码，并复用 R1 的独立覆盖分母规则与反例。新增可执行实验比较、有界诊断以及逐项授权的合同修订；不是说方法论 v0.4 已全部实现。运行依赖仅 Python 标准库；领域实验另需其声明的工具。没有前端，不把大量 PASS 当作整个系统可靠的证明。

```console
python -m pip install .
yanji demo --output demo-run
```

演示保存错误候选的 FAIL，经过脚本模拟 Agent 修复及真实 SQLite 实验复验，再通过强制导出入口生成 `demo-run/delivery/artifact`。这不冒充 AI 模型评测。

`yanji method-demo --output controlled-run` 运行真实 SQLite 对照诊断及五种坏实验。合同修订改为提案、外部操作者逐项授权、重新验收；旧版直接 `revise --contract` 不再放行。需求充分性和外部发布权限接管仍在本轮范围之外。

本轮安装包、实际反例与验证记录见 [0.4 验证记录](results/method-controls/README.md)。

完整使用方式、合同、外部检查包与 Agent 命令协议见 [产品说明](docs/PRODUCT.md)；成品运行结果、安装包和保留反例见 [产品验证记录](results/product/README.md)。实现完成标准见 [PRODUCT_PLAN.md](PRODUCT_PLAN.md)，R1 的复用边界见 [R1_REUSE.md](R1_REUSE.md)。下文保留原始实验说明；`testlab` 仍可独立使用。

## 当前有哪些东西

| 部分 | 来源与职责 |
| --- | --- |
| `src/yanji/` | 新产品：合同义务、任务历史、多文件快照、可选 Agent 循环、外部工具、逐项反馈与实际交付门禁。 |
| `src/veritrail/` | 从 VeriTrail 固定提交抽取的 M 验收计划、证据导入、规则裁决、报告及递归依赖。原字节不改。 |
| `contracts/` | 各领域固定的范围、性质、实验前提和最小闭环。由 Agent 根据实验任务展开，可讨论并版本化。 |
| `src/testlab/ledger.py` 等 | 本仓库新写的领域观察器：实际执行、注入故障、读取权威状态。不是验迹已有的通用适配器库。 |
| `src/testlab/harness.py` | 本实验新写的宿主流程：冻结实际执行副本、绑定合同和工具、调用 M、交付前重新检查。 |
| `experiments/` | 各领域初始缺陷候选、根据真实 FAIL 反馈修复的候选，以及攻击观察器的反例。 |
| `tests/` | 上游原测试，以及领域实验和交付边界的反例测试。 |

来源为 [VeriTrail `227cc93`](https://github.com/NoctilumeDev/VeriTrail/tree/227cc93f06d0f02eb00f4651c9168592a1141ff6)。完整清单和排除项见 [UPSTREAM.json](UPSTREAM.json)，许可见 [LICENSE](LICENSE) 和 [NOTICE](NOTICE)。原字节抽取的是**验收子集**，不是全部 M 能力；上游 CLI、浏览器产品入口、R1 私有运行管线和前端没有搬入。

## 第一轮实验

固定付款方余额 1000、收款方余额 0、转账金额 125，分别观察：

1. 正常转账后，两边余额与一条流水一致。
2. 同一业务号的两个进程在观察器控制的时点并发进入，仍只扣款一次。
3. 第一次已提交、调用方确认被模拟丢弃后，重试不重复扣款。
4. 观察器让收款更新触发 SQLite 错误，扣款和流水必须整体回滚。

初始候选在第 2、4 项失败。修复把查重、两边余额更新和流水放到同一事务，并添加唯一约束；同一合同下复验通过。真实读取到的差异、原报告和后续审查发现见 [实验记录](results/README.md)。

这里 M 检查绑定、证据充分性、规则和裁决；**并发、事务是否生效的领域事实由实际实验产生**。不是看到源码里有锁或事务就放行，也不是相信候选自己打印的 `PASS`。

## 三个跨领域实验

M 原始裁决代码保持不变。宿主按合同的 `domain` 选择观察器，保存实际执行副本、观察器源码、外部工具身份和原始证据，再调用同一 M API。

| 领域 | 实际实验 | 明确范围 |
| --- | --- | --- |
| 分布式 | 两个 HTTP 服务各持独立数据库；代理在收款提交后断开响应；杀死并重启付款服务，再重试 | 本机多个进程、真实 TCP/HTTP、已声明故障窗口；非多机共识或任意网络分区 |
| 编译器 | 小型 IR 优化器输出经 GCC 编译运行，与原产物及独立解释器比较；穷举 1280 个输入 | 五个无符号 8 位表达式；不主张完整编译器正确性或性能提升 |
| 操作系统 | C 探针通过真实 Linux `mmap`、`fork`、`mprotect` 检查父子页隔离、只读写入及内核信号 | 一页、一子进程、记录的内核；不等于验证整个 Linux 或 MiniLinux |

三组均保留缺陷与修复候选。分布式另有“中途重复收款、之后补偿成正确终态”的反例，检验观察器是否只看结果。结果与已发现的错误放行记录见 [跨领域实验记录](results/cross-domain/README.md)。

## 运行

Python 3.10 或更高，运行依赖仅标准库。在本仓库目录内：

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install .

# 缺陷候选：预期 M FAIL，退出码 1。
.venv/Scripts/python -I -m testlab run --candidate experiments/ledger/candidate.py --contract contracts/ledger-v1.json --output runs/buggy

# 修复候选：预期 M PASS，退出码 0。
.venv/Scripts/python -I -m testlab run --candidate experiments/ledger/candidate_fixed.py --contract contracts/ledger-v1.json --output runs/fixed

# 在真正使用结果前，针对当前产物与合同重新检查。
.venv/Scripts/python -I -m testlab check --candidate experiments/ledger/candidate_fixed.py --contract contracts/ledger-v1.json --output runs/fixed

python scripts/test_all.py
```

Linux + GCC 下运行三个领域的缺陷、修复控制及交付复查：

```bash
.venv/bin/python -I scripts/run_domains.py --output runs/cross-domain
```

Linux 使用 `.venv/bin/python`。运行目录必须是新目录，防止成功结果覆盖原失败。输出包含候选副本、冻结计划、进程记录、真实数据库、观察事实、M 报告和宿主 receipt。

`scripts/run_domains.py --domains distributed compiler ...` 可选择领域。原生 Windows 上的 Linux 页保护实验明确返回 `PENDING`；必须在真实 Linux（包括 WSL）运行，不能用跳过测试冒充通过。GCC 从 PATH 查找，缺工具同样不放行。

退出码 `0` 只表示**当前候选在该合同与已完成实验下，本地交付检查通过**；`1` 表示没有交付资格；`2` 表示命令或输入错误。当前没有自动部署动作。

## 现在约束到了哪里

- M 使用原来的 `PASS / FAIL / INCONCLUSIVE / PENDING`，不新造一套相似状态。已观察到的有效反例可以判 FAIL；未有效执行的实验不能伪装成性质成立或性质失败。
- 本轮缺证、合同或产物错配、原始数据库被修改、PASS 后修改候选，都不能沿用原资格。
- 超时或中止不能当作完成。宿主重新检查合同、实际执行副本、工具和留存文件，然后重算 M 裁决。
- Agent 可以提出修复，但当前合同不因修复需要而静默缩小。合同变化需要新一轮验收。

以上单次命令是旧 `testlab` 实验接口。新的 `yanji run` 可以调度操作者配置的 Agent 命令并执行有限修复循环；`yanji deliver` 控制实际导出。现有 harness 仍须主动接入这个入口并管理发布权限，不能把聊天里的“完成了”当作放行。详细退出码和协议以[产品说明](docs/PRODUCT.md)为准。

## 可信边界与下一步

本轮信任宿主、观察器、M、Python/SQLite 及宿主保存的 receipt。哈希用于发现改动和错配，不是数字签名；它不能抵御拥有相同系统权限、能重写全部可信记录的恶意进程。内置实验执行已审阅候选；外部命令由操作者选择，不是任意代码沙箱。

各领域的结论都受上述范围限制。初始 SQLite 实验的丢确认是模拟；新增 HTTP 实验实际断开了响应连接，但仍不是完整分布式系统或全部并发时序。编译器依赖可信的已安装 GCC 工具链，当前记录驱动程序身份，并未独立证明其所有内部工具。通过也不证明合同没有遗漏，更未证明整体节省了人的认知成本。

下一步以新反例决定改哪里：扩大各领域的故障与输入范围；接入真实 agent harness 的交付入口；做普通 Agent 与该流程的对照，记录漏检、误拒、人工时间和验收能力维护成本。先得到结果，再决定扩展哪些 M 能力。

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
