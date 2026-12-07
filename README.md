# test

这是验迹 M 的独立实验仓库。主线是：**人和 Agent 明确要求，Agent 实现并组织实验，验收检查约定是否成立，失败后修复、复验，满足条件才获得本轮交付资格。**

先用能复跑的反例检验这条流程能到哪里。没有前端，不依赖 R1，不把大量 PASS 当作整个系统可靠的证明。

## 当前有哪些东西

| 部分 | 来源与职责 |
| --- | --- |
| `src/veritrail/` | 从 VeriTrail 固定提交抽取的 M 验收计划、证据导入、规则裁决、报告及递归依赖。原字节不改。 |
| `contracts/ledger-v1.json` | 本轮固定的范围、四项性质、实验前提和最小闭环。由 Agent 根据实验任务展开，可讨论并版本化。 |
| `src/testlab/ledger.py` | 本实验新写的领域观察器：启动真实子进程、准备故障、直接读取 SQLite。不是验迹已有的通用适配器库。 |
| `src/testlab/harness.py` | 本实验新写的宿主流程：冻结实际执行副本、绑定合同和工具、调用 M、交付前重新检查。 |
| `experiments/ledger/` | 初始缺陷候选与根据真实 FAIL 反馈修复的候选。两份都保留。 |
| `tests/` | 上游原测试，以及领域实验和交付边界的反例测试。 |

来源为 [VeriTrail `227cc93`](https://github.com/NoctilumeDev/VeriTrail/tree/227cc93f06d0f02eb00f4651c9168592a1141ff6)。完整清单和排除项见 [UPSTREAM.json](UPSTREAM.json)，许可见 [LICENSE](LICENSE) 和 [NOTICE](NOTICE)。这次抽取的是**验收子集**，不是全部 M 能力；上游 CLI、浏览器产品入口、R1、前端没有搬入。

## 第一轮实验

固定付款方余额 1000、收款方余额 0、转账金额 125，分别观察：

1. 正常转账后，两边余额与一条流水一致。
2. 同一业务号的两个进程在观察器控制的时点并发进入，仍只扣款一次。
3. 第一次已提交、调用方确认被模拟丢弃后，重试不重复扣款。
4. 观察器让收款更新触发 SQLite 错误，扣款和流水必须整体回滚。

初始候选在第 2、4 项失败。修复把查重、两边余额更新和流水放到同一事务，并添加唯一约束；同一合同下复验通过。真实读取到的差异、原报告和后续审查发现见 [实验记录](results/README.md)。

这里 M 检查绑定、证据充分性、规则和裁决；**并发、事务是否生效的领域事实由实际实验产生**。不是看到源码里有锁或事务就放行，也不是相信候选自己打印的 `PASS`。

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

Linux 使用 `.venv/bin/python`。运行目录必须是新目录，防止成功结果覆盖原失败。输出包含候选副本、冻结计划、进程记录、真实数据库、观察事实、M 报告和宿主 receipt。

退出码 `0` 只表示**当前候选在该合同与已完成实验下，本地交付检查通过**；`1` 表示没有交付资格；`2` 表示命令或输入错误。当前没有自动部署动作。

## 现在约束到了哪里

- M 使用原来的 `PASS / FAIL / INCONCLUSIVE / PENDING`，不新造一套相似状态。已观察到的有效反例可以判 FAIL；未有效执行的实验不能伪装成性质成立或性质失败。
- 本轮缺证、合同或产物错配、原始数据库被修改、PASS 后修改候选，都不能沿用原资格。
- 超时或中止不能当作完成。宿主重新检查合同、实际执行副本、工具和留存文件，然后重算 M 裁决。
- Agent 可以提出修复，但当前合同不因修复需要而静默缩小。合同变化需要新一轮验收。

**当前是一个实验 CLI，修复仍由外部 Agent 完成。** 这次由本次协作中的 Agent 根据失败报告修复，再调用 CLI。尚未实现自动调度 Agent，也没有安装到任何现有 harness 的强制交付入口。接入方必须使用本工具的退出码／交付检查，不能把聊天里的“完成了”当作放行。

## 可信边界与下一步

本轮信任宿主、观察器、M、Python/SQLite 及宿主保存的 receipt。哈希用于发现改动和错配，不是数字签名；它不能抵御拥有相同系统权限、能重写全部可信记录的恶意进程。只执行仓库内已审阅的实验候选，不是任意代码沙箱。

这只是本机 SQLite 的有限场景。模拟丢确认不是实际网络故障；两个进程不是完整分布式系统；一次调度不是全部并发时序。通过也不证明合同没有遗漏，更未证明整体节省了人的认知成本。

下一步以新反例决定改哪里：换一个不同领域验证可复用部分；接入真实 agent harness 的交付入口；做普通 Agent 与该流程的对照，记录漏检、误拒、人工时间和验收能力维护成本。先得到结果，再决定扩展哪些 M 能力。
