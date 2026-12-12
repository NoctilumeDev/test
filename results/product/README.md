# 0.3 安装包检查记录

当时的 0.3 安装包在四组实验中都能发现故意设置的错误；修复后重新检查，并实际导出、读回了验过的文件。一个“先多收款、之后再改回账目”的程序仍被判为失败。下面保留通过结果，也保留检查工具和测试自身出错的经过。

## 当时的版本与安装包

产品源码提交：`c82bc80d8bd72737e569250fe92434b395bb439c`。M 来自 `227cc93f06d0f02eb00f4651c9168592a1141ff6`，核对确认 39 个上游文件的内容未改动。从 R1 借用的规则与错误案例已列在 [R1_REUSE.md](../../R1_REUSE.md)。

最终测试提交为 `32dde2bff806645edd57fdb87023ab4ac1ffaf5c`，产品源码与上述提交相同；[当时 Windows / Ubuntu CI 均通过](https://github.com/NoctilumeDev/test/actions/runs/47856681627)，包括源码测试、实际安装、转账演示和 Linux 的三组完整交付流程。

本目录的 [安装包](veritrail_testlab-0.3.0-py3-none-any.whl) 是当时实际运行最终本地检查的 wheel，SHA-256 为 `d68b9f408b22d50aa9a0d756c457b7608a0562a35b8e173ec813166af0d96a51`。它包含全部 61 个源码/样例文件，逐字节匹配当时的本地源码，RECORD 清单校验通过；四份样例合同的换行在 wheel 为 CRLF、Git 为 LF，统一换行后内容一致。

## 最终安装包结果

| 领域 | 原缺陷 | 修复后 | 真实导出后复核 | 范围 |
|---|---|---|---|---|
| SQLite 转账 | FAIL | PASS | DELIVERED / eligible | 真实数据库、并发重复、丢确认重试、回滚 |
| 分布式转账 | FAIL | PASS | DELIVERED / eligible | 本机两个 HTTP 服务、独立数据库、断响应、服务重启 |
| 编译器 | FAIL | PASS | DELIVERED / eligible | 五种 u8 IR 表达式、1280 输入、真实 GCC 产物与单独计算的正确结果 |
| Linux 内存 | FAIL | PASS | DELIVERED / eligible | 真实 mmap/fork/mprotect、父页读回与内核信号 |

表中的 `DELIVERED / eligible` 表示当时已导出，且复核仍允许导出。分布式实验中，第三个程序“先重复收款、之后再改回正确账目”仍为 FAIL。最后账目正确，不能掩盖之前已经发生的重复收款。

Windows 保存了 2 次任务尝试，Linux 保存了 7 次；当时从最终 ZIP 逐一重查了每次尝试收据中的文件哈希。导出后的 status 和实际 artifact 哈希也由当时的安装产品重新读回。Windows 演示用脚本模拟 Agent 修复，不是 AI 模型能力评测；源码测试另检查真实外部验证命令、多文件程序、提问和回答、运行限制、取消、合同修改、缺少证据、记录被改以及旧 PASS 被重复使用的情况。

- [installed-windows-demo.zip](installed-windows-demo.zip)：错误→脚本修复→独立实验→导出与最终读回。
- [installed-linux-domains.zip](installed-linux-domains.zip)：三组完整任务、所有待测程序、原始观察记录、M 检查包、导出物与最终读回。
- [validation-logs.zip](validation-logs.zip)：本地源码检查、最终安装包运行日志及验证驱动。
- [manifest.json](manifest.json)：版本、结果、原始材料归档及安装包的 SHA-256 清单；这份说明文字由 Git 保存版本。

归档保留运行当时的绝对路径。把文件解压到另一台机器，不表示那台机器已经通过检查；应在新环境重新运行。

## 没有抹去的失败

1. 并行开发时，Linux 源码测试期间宿主源码发生变化，工具版本检查拒绝了旧结果。该次不能计作最终通过，记录在 [first-checks.json](first-checks.json)。
2. [首轮 CI](https://github.com/NoctilumeDev/test/actions/runs/47853559573) 没有完整收集到分布式正确程序的运行结果。旧测试删除了临时材料，所以原 CI 为什么失败仍为 UNKNOWN。后来只将 ready JSON 写入延迟 50ms，就重现了一个可能解释该现象的真实问题：旧检查工具在三个场景中都读到了只写一半的文件；换成修复后的工具，同一个程序的三个场景都完整运行。修复没有放宽 PID、端口或健康检查，还增加了文件一直写不完、PID 错误的真实进程测试。修复前后的版本、重现过程和材料在 [readiness-counterexample.zip](readiness-counterexample.zip)。测试此后会先保留失败材料，再删除临时目录。
3. [第二轮 CI](https://github.com/NoctilumeDev/test/actions/runs/47854795972) 的 Linux 全部通过，Windows 发现真实 8.3 路径别名问题：`RUNNER~1` 与长路径指向同一目录，但按文字比较会把它们当成两个目录。重现时，同一个待测目录竟能同时充当检查工具包。修复先拒绝链接，再统一实际长路径；同一错误输入会在创建进程前被拒绝。前后材料在 [windows-path-alias-counterexample.zip](windows-path-alias-counterexample.zip)。
4. 中间一次 Linux 本地安装试跑成功后，`/tmp` 中的环境与证据在后续读回时已不存在。该次只保留输出，不用于证明最终通过；最后重新在持久目录运行，并在进程结束前归档、读回。
5. [第三轮 CI](https://github.com/NoctilumeDev/test/actions/runs/47855891350) 的路径隔离测试已全部通过，但检查“发布过程中被修改”的测试仍用短路径寻找长路径目标，结果根本没有制造出预定故障。测试检查了 `edited == [True]`，因此明确报错，没有把未执行的攻击算作通过。随后修正目标路径，继续要求故障必须真正发生；产品源码与最终 wheel 未因此改变。原失败见 [test-injection-path-failure.zip](test-injection-path-failure.zip)。

两个中间版本的 wheel、原失败日志和已有正反例分别保留在 `pre-readiness-fix/` 与 `post-readiness-before-alias-fix/`，不要把它们当作最终版本。

## 结论范围

这些结果说明：在要求事先固定、主机和检查工具可靠的前提下，这几组实验能够发现错误、报告缺少的证据、在修复后重跑，并导出确实验过的文件。它们不证明整个操作系统、通用编译器或任意分布式系统正确，也不证明要求没有遗漏或已经让用户更省心。外部 Agent 工具仍须真正使用这里的交付入口；生产发布凭据和权限也须放在受保护的运行环境中。
