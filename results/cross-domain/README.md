# 跨领域实验 · 2026-12-07

本轮让同一套 M 验收核心接收分布式、编译器和操作系统的真实运行证据。**M 上游代码未修改；新增的是领域观察器与宿主接入。** 候选缺陷是有意设置的控制，不是盲测生产仓库的未知漏洞。

## 最终有界结果

| 领域 | 实际执行与初始反例 | 修复后 | M |
| --- | --- | --- | --- |
| 分布式 | 付款服务、收款服务、故障代理为真实 HTTP 子进程；丢响应、付款服务崩溃重启后，扣收款均重复为 250、两条流水 | 同一业务号持久去重，恢复待定操作后两边各处理 125、各一条流水，付款状态 SETTLED，最终 HTTP 200 | FAIL → PASS |
| 编译器 | 优化前后 IR 经真实 GCC 编译运行；1280 个输入中 513 处不同，含 `x=255,k=1` 的回绕 | 将错误的恒真折叠改成有边界条件的比较，仍实际变换 IR；1280 项全部一致 | FAIL → PASS |
| 操作系统 | 真实 Linux 页映射；子进程写 99 污染父页，只读页也能写 | 私有映射后父页保持 17；写只读页产生内核 SIGSEGV，写后标记不存在 | FAIL → PASS |

最终 Linux 正反例使用同一合同、同一领域观察工具，仅候选不同；全部检查到预期结果，并复查了修复候选的交付资格。[原始七轮运行包](final-linux.zip)包含三组正反例和分布式补偿反例，哈希、合同及产物身份见 [final-index.json](final-index.json)。

可读事实对照：[分布式](distributed-comparison.json)、[编译器](compiler-comparison.json)、[操作系统](operating_system-comparison.json)。操作系统执行环境是 WSL 的真实 Linux 内核，不是 MiniLinux，也不是 Python 模拟页表。

## 本轮最重要的反例：M 曾错误放行

额外构造了 `candidate_compensating.py`：第一次收款 250、留下两条持久流水；调用重试时，补偿并删除多余流水，最终变成 125 和一条流水。

旧观察器虽然保留了中间状态，生成性质时却只看最终账目。因此：

```text
实际中间状态违约
→ 旧观察器仍提交三个 true
→ M PASS
→ 宿主也给出 delivery_eligible=true
```

这是实际重现并留存的错误放行，不是猜测。[原始错误 PASS](initial-distributed-compensating-before-review.zip)里保留着当时的工具源码、合同、原始数据库和 HTTP/代理记录；其中 `after_first` 为 250、两条 CREDITED，而最终为 125、一条。

没有修改合同或该反例候选。修复观察器后，把已捕获的 `after_first / after_restart_before_retry / after_requests / after_cleanup` 都纳入至多一次扣收款与账目对应检查。这个反例保持有效、完整的观察，但现在被 M 判为 **FAIL**；正常修复候选仍然 **PASS**。

这说明 M 可以复用裁决机制；合同到观察事实、事实到判据的对应关系仍然要检验。**证据文件齐全、哈希匹配、M 能复算，并不能自动补齐观察器遗漏的领域条件。** 本轮只补齐已采集检查点，不声称覆盖检查点之间的全部瞬时状态或所有时序。

## 工具链和安装边界也接受了检查

- 新领域缺少 `fact_validity` 时，宿主不再错误回退到旧 SQLite 兼容逻辑；缺有效观察不能提交成立的性质。
- 编译器记录实际执行文件运行前后及留存时的哈希。运行后替换文件会使证据无效。GCC 内部工具、头文件和运行库仍是可信安装环境的一部分。
- Linux 探针实际读取父页和内核 `waitpid` 状态。取消清理先核实子进程仍归自身所有，避免用已回收的 PID/进程组号发信号。
- 安装包首次在 Windows venv 中运行分布式实验时，启动器 PID 与真实服务 PID 不同，得到 **PENDING**。修复为使用已绑定的基础解释器直接启动后，严格 PID 校验和安装包复验通过。旧轮九个记录中的服务 PID 均核查为已退出；没有宣称曾发生已证实的进程泄漏。
- 原生 Windows 上请求 Linux 内存实验明确得到 **PENDING**。这项结果不能替代 WSL/Linux 的真实实验。

安装包材料：[首次安装验证（包含 PENDING）](initial-installed-windows.zip)、[Windows 修复后复验与 OS 不可用记录](final-windows-reviewed.zip)。本地测试和复验日志见 [local-check-logs.zip](local-check-logs.zip)。原始首败与工具变化前的历史轮次见 [initial-index.json](initial-index.json)。CI 在 Windows/Linux 分别回归，并在 Linux 上强制执行全部三领域的安装包实验；实际状态以 [Actions](https://github.com/NoctilumeDev/test/actions) 为准。

## 能据此得出什么

三个不同领域都能接入同一 M 裁决器，完成有界的失败反馈、修复和复验；不需要 R1 参与这几组实验。每个领域仍需自己的可信观察、语义判据与反例，M 本身不会生成这些专业能力。

这些结果没有证明所有分布式故障、所有编译器优化或整个操作系统正确，也没有证明人的总认知成本已下降。当前没有接入不可绕过的生产交付入口；通过只给当前合同、产物和已完成实验的本地资格。
