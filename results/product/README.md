# 0.3 成品验证与保留反例

产品源码坐标：`c82bc80d8bd72737e569250fe92434b395bb439c`。M 仍来自 `227cc93f06d0f02eb00f4651c9168592a1141ff6`，39 个上游文件的原字节验证未改变。R1 复用的是明确列出的规则与反例，见 [R1_REUSE.md](../../R1_REUSE.md)。

最终测试坐标为 `32dde2bff806645edd57fdb87023ab4ac1ffaf5c`，与上述产品源码相同；[Windows / Ubuntu CI 均通过](https://github.com/NoctilumeDev/test/actions/runs/47856681627)，包括源码测试、实际安装、转账演示和 Linux 的三领域完整交付流程。

本目录的 [安装包](veritrail_testlab-0.3.0-py3-none-any.whl) 是实际执行最终本地验证的 wheel，SHA-256 为 `d68b9f408b22d50aa9a0d756c457b7608a0562a35b8e173ec813166af0d96a51`。它包含全部 61 个源码/样例文件，逐字节匹配本地源码，RECORD 清单校验通过；四份样例合同的换行在 wheel 为 CRLF、Git 为 LF，规范化合同内容一致。

## 最终安装包结果

| 领域 | 原缺陷 | 修复后 | 真实导出后复核 | 范围 |
|---|---|---|---|---|
| SQLite 转账 | FAIL | PASS | DELIVERED / eligible | 真实数据库、并发重复、丢确认重试、回滚 |
| 分布式转账 | FAIL | PASS | DELIVERED / eligible | 本机两个 HTTP 服务、独立数据库、断响应、服务重启 |
| 编译器 | FAIL | PASS | DELIVERED / eligible | 五种 u8 IR 表达式、1280 输入、真实 GCC 产物与独立 Oracle |
| Linux 内存 | FAIL | PASS | DELIVERED / eligible | 真实 mmap/fork/mprotect、父页读回与内核信号 |

分布式“中途重复收款、之后补偿为正确终态”的第三候选仍为 FAIL。不能用最终状态掩盖已观察到的违例。

Windows 留存 2 次任务尝试，Linux 留存 7 次；全部 attempt receipt 中的文件哈希已从最终 ZIP 逐一重查。交付后的 status 和实际 artifact 哈希也经过当前安装产品读回。Windows 演示的修复进程明确是脚本模拟 Agent，不是 AI 模型能力评测；源码测试另覆盖真实外部验证命令、多文件候选、提问/回答、预算、取消、合同修订、缺证、篡改和旧 PASS。

- [installed-windows-demo.zip](installed-windows-demo.zip)：错误→脚本修复→独立实验→导出与最终读回。
- [installed-linux-domains.zip](installed-linux-domains.zip)：三个领域完整任务、所有候选、原始取证、M bundle、导出物与最终读回。
- [validation-logs.zip](validation-logs.zip)：本地源码检查、最终安装包运行日志及验证驱动。
- [manifest.json](manifest.json)：坐标、结果与二进制证据归档、安装包的 SHA-256 清单；说明文本由 Git 版本绑定。

归档保存当时的绝对执行坐标，不把解压到另一台机器的材料自动授予新交付资格。要取得新环境的资格，应在新环境复跑。

## 没有抹去的失败

1. 并行开发时，Linux 源码测试期间宿主源码发生变化，工具身份门禁拒绝旧结果。该次不能计作最终验证，记录在 [first-checks.json](first-checks.json)。
2. [首轮 CI](https://github.com/NoctilumeDev/test/actions/runs/47853559573) 的分布式正确候选没有完成取证。旧测试删除了临时材料，原 CI 的精确原因仍为 UNKNOWN。随后控制变量复现了一个相容的真实缺陷：仅延迟 ready JSON 写入 50ms，旧观察器三场景都读到半写文件而失败；同一候选、修复后的观察器三场景全部完整。修复没有放宽 PID、端口或健康检查，并增加半写永不完成、错误 PID 的真实进程反例。原基线、受控反例、修后材料在 [readiness-counterexample.zip](readiness-counterexample.zip)。测试现在会在删除临时目录前保留失败材料。
3. [第二轮 CI](https://github.com/NoctilumeDev/test/actions/runs/47854795972) 的 Linux 全部通过，Windows 暴露真实 8.3 路径别名问题：`RUNNER~1` 与长路径指向同一目录，但词法比较把它们当成不同目录。受控复现曾允许同一候选目录充当验证包。修复先拒绝链接，再统一实际长路径；同一反例现于创建进程前被拒绝。前后材料在 [windows-path-alias-counterexample.zip](windows-path-alias-counterexample.zip)。
4. 中间一次 Linux 本地安装试跑成功后，`/tmp` 中的环境与证据在后续读回时已不存在。该次只保留输出，不用于最终资格；最终重新在持久目录执行并在进程结束前归档、读回。
5. [第三轮 CI](https://github.com/NoctilumeDev/test/actions/runs/47855891350) 的所有运行时路径隔离反例已通过，但发布窗口测试本身仍用短路径定位长路径目标，导致预定的故障未注入。测试明确检查 `edited == [True]`，因此没有把未执行的攻击算作通过。随后修正测试的目标坐标，保留“必须真正注入”的断言；产品源码与最终 wheel 未因此改变。原失败见 [test-injection-path-failure.zip](test-injection-path-failure.zip)。

两个中间版本的 wheel、原失败日志和已有正反例分别保留在 `pre-readiness-fix/` 与 `post-readiness-before-alias-fix/`，不要把它们当作最终版本。

## 结论范围

这些结果支持“在冻结合同、可信观察器和宿主边界内，完整流程可以拒绝错误、反馈缺证、修复复验并导出验过的字节”。它们不证明完整操作系统、通用编译器或任意分布式系统正确，也不证明合同没有遗漏或已降低用户总体认知成本。外部 Agent harness 需实际接入本交付入口，生产部署权限也需由受保护宿主管理。
