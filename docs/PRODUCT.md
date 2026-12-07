# 验迹命令行产品 0.3

`yanji` 把合同、候选、取证、M 裁决、修复复验和实际交付接成一个任务。`testlab` 保留原有单次实验接口。没有前端、模型账号依赖或必选 Agent 厂商。

## 从安装包运行

Python 3.10 或以上：

```console
python -m pip install .
yanji demo --output demo-run
```

`demo` 先运行错误的 SQLite 转账候选，保存 FAIL；再调用明确标为“脚本模拟 Agent”的修复进程，重新运行真实数据库/并发/故障实验，只有通过后才生成 `demo-run/delivery/artifact`。模拟进程只演示协议，不是模型能力或用户节时对照实验。

也可以手动使用：

```console
yanji sample --domain ledger --output example
yanji --store host init --task payment --contract example/contract.json --workspace example/workspace
yanji --store host work-order --task payment
yanji --store host verify --task payment
```

第一轮应 FAIL。让 Agent 根据反馈修复 `example/workspace`，或者把样例的 `example/fixed/candidate.py` 复制过去，然后：

```console
yanji --store host verify --task payment
yanji --store host status --task payment
yanji --store host deliver --task payment --output release
```

输出均为 JSON。`verify`/`run` 未取得交付资格时退出码 2；输入/完整性错误为 1，中断为 130。`status` 是查询，退出 0 只表示成功查询，应读取 `delivery_eligible`。`deliver` 不覆盖已有目标。修改工作目录后旧结果失效；需要再次验收。

候选必须是独立的交付树，不能包含 `.git` 或链接，不能与宿主存储互相包含。多个源码文件、子目录和空目录都属于快照；交付复制验过的快照。宿主历史不放进候选目录。

## 合同是什么

`sample` 提供完整 v1 JSON。人和 Agent 可以讨论并生成它；CLI 验证结构和引用，不能证明自然语言已经充分表达人的用途。

| 字段 | 责任 |
|---|---|
| `goal`, `scope` | 本轮目标和有限范围 |
| `assumptions`, `exclusions`, `controls` | 明示依赖、未承诺能力及实验控制条件 |
| `open_questions` | 影响验收的未决问题；非空时不执行验收 |
| `artifact.entrypoint` | 内置观察器使用的相对入口；完整目录仍被绑定 |
| `checks` | 操作者指定的观察器或冻结的外部检查包 |
| `obligations` | 独立于结果的强制分母；不变量、闭环、前提与关系 |

每个 obligation 都有 `id`, `kind`, `statement`, `left`, `operator`, `right`。事实引用例如 `{"check":"native","path":"/facts/value"}`；right 可以是字面量，也可以引用另一检查的事实。这样多个领域检查与跨检查关系进入同一个 M 裁决。

至少有一项 `invariant` 和一项 `closure`。闭环防止“什么也没做，所以没违反规则”。所有检查必须被义务引用；重复、缺失、空分母和悬空引用直接拒绝。整数、布尔、字符串、数组和对象沿用 M 的规范 JSON；本版本不用浮点判据。

`precondition` 是充分性要求。适配器仍必须对每个事实标记是否具备观察资格：例如编译器基线与独立 Oracle 不符时，相关语义结果无资格。不是因为某个全局前提缺失，就抹去另一个已合格的反例。控制变量的说明本身不构成证明，应当有对应的前提或关系判据和原始观察。

修订用 `revise --contract new.json`：保持合同 id、增加 version；旧尝试保留，原交付资格失效。不允许执行 Agent 为了通过自动删条目。`answer --text ...` 保存回答；冻结合同中的问题必须通过显式修订解决。普通 Agent 提问的回答会进入下一份 work-order。

如果初始化/修订时冻结检查包失败，该次修订保留为 BLOCKED。修复环境后提交更高 version 的修订恢复；本版本不覆写失败的工具冻结目录，也没有单独的工具冻结重试命令。

## 外部专业工具与多文件项目

内置观察器是已有四组有界实验：`ledger`、`distributed`、`compiler`、`operating_system`。它们的入口与协议是样例特定的，不能仅换一个文件名就验证任意系统。OS 实验需要真实 Linux 和 GCC；Windows 原生运行会保持未完成。

通用接入口是操作者提供的可信检查包：

```json
{
  "id": "native",
  "adapter": {
    "kind": "command",
    "pack": "/absolute/operator-owned/probe",
    "argv": ["{python}", "-I", "{pack}/observe.py", "{candidate}", "{output}"],
    "timeout_seconds": 60
  }
}
```

创建/修订任务时复制并冻结 pack。pack 与候选必须分离；执行的是冻结包。`argv` 必须引用 `{pack}`，不能指向原包的可变脚本路径。Python 包内有本地 import 时使用 `-B` 防止生成缓存污染冻结包。`argv` 直接执行，不经过 shell。占位符有 `{python}`, `{pack}`, `{candidate}`, `{output}`, `{request}`, `{response}`。命令同时从 stdin 收到请求 JSON；可选用参数指定的 request 文件。检查器运行后写 `{response}`：

```json
{
  "facts": {"executed": true, "value": 42},
  "fact_validity": {"executed": true, "value": true},
  "execution_complete": true,
  "raw_evidence": ["actual.txt"]
}
```

宿主绑定本轮任务、合同、候选及工具身份；保存 stdout、stderr、响应及原始文件。所有事实，包括数字，都需显式有效性。缺测、超时和环境不支持不得伪造为业务 false。有效负面结果应正常退出并提交 `facts`，由 M 判 FAIL。进程退出 0 或响应中的 `PASS` 不授予资格。

外部检查器及其专业判据、所依赖的子工具与环境是信任边界；冻结入口程序不等于冻结整台机器。宿主检查结构、来源绑定和保存完整性，不能从一段伪造日志推导真实世界。接入新领域必须审查判据、取证方式、扰动与适用范围；M 不替代 QEMU、GCC、数据库或领域 Oracle。

## 连接 Agent harness

可以让现有 Agent 调用 `work-order`、修改候选后调用 `verify`、读取反馈、修复再验。要由宿主驱动有限循环，提供 Agent 命令 JSON：

```json
{
  "argv": ["/path/to/agent-wrapper", "{request}", "{response}", "{workspace}"],
  "timeout_seconds": 300
}
```

```console
yanji --store host run --task payment --agent agent.json --max-attempts 3
```

包装程序读取请求（文件或 stdin），只能修改允许的 workspace，完成本轮后写 response 文件：

- `{"action":"candidate"}`：请求宿主取证验收。
- `{"action":"ask","questions":["这项用途是否包括……？"]}`：等待回答。
- `{"action":"blocked","reason":"当前缺少……"}`：说明未完成原因。

`done` 不是合法响应；预算耗尽、提问、工具错误都不是任务完成。修复循环停止于合格、需人输入、阻塞、取消或预算耗尽。`max-attempts` 是本次 run 的循环次数，timeout 是每条命令的期限（最长一天）；本版本没有跨手动重启的任务累计时限。`run` 合格后仍需 `deliver` 导出；只认确切最新合同与候选。Agent 命令协议是接口，接入特定厂商的包装程序仍需配置。

## 如何解释结果

M 四态与任务状态分开。合格且有效的反例是 FAIL；缺少必需证据不能 PASS；身份/结构矛盾可能为 INCONCLUSIVE；任务等待输入或耗尽预算仍是未完成。交付还要求执行完整、快照和工具未变以及记录一致。

每次尝试保存 request、contract、工具来源、完整候选、各检查原始材料、observations、M bundle、逐项 ledger/feedback 和宿主 receipt。交付入口重新由合同生成计划及分母、重算裁决，核对当前目录与当时快照，再原子发布 artifact 和交付 receipt。合同修订、失败、回答与交付事件保留。

交付收据证明固定快照及其核验时点，不承诺工作目录永久不变。任务锁约束本产品操作，外部编辑器不受此锁控制；核验后即使有人改动工作目录，导出的仍是原先验过的快照，下一次 `status` 会把当前工作目录资格标为 STALE。

## 限制

该 gate 能控制自己的导出动作。宿主、任务存储、指定工具和已确定的合同语义是信任前提；同一账户的恶意进程若拥有改写全部宿主的权限，仍可绕过它。进程组/Job Object 管理超时和子进程生命周期，不等于恶意代码隔离。实际生产发布需要把部署凭据与交付入口放在受保护的执行环境。

哈希不证明判据正确，不证明覆盖所有未来行为，也不证明合同充分。已有 Linux 实验不等于实现或验收完整 OS；固定 IR 实验不等于通用编译器证明。`controls` 的自然语言不由核心自动解释，观察器必须把相关条件落实为事实和规则。减少人工审查的净收益尚未通过用户对照实验证明。
