# 以往实验和出过的问题

[主页](../../../README.md) · [运行示例](index.md) · [本次报告](../../../results/language-review/2026-12-12/README.zh-CN.md) · [English](../../en/examples/history.md)

下面的记录只说明当时那个版本、那套环境下发生了什么。归档里的路径、命令输出和旧结果保持原样。换程序或换环境后，请重新运行检查。

## 2026 年 12 月 7 日，本机转账

本来只转 125，付款方却少了 250。另一次实验里，收款方没收到钱，付款方却少了 125。程序修复时加了数据库事务，并要求转账编号唯一。检查工具后来也修过，取消时要清理子进程，没读到结果时不能报成业务失败。

| 记录 | 看什么 |
| --- | --- |
| [首次失败](../../../results/2026-12-07/01-initial-failure.zip)和[首次修复](../../../results/2026-12-07/02-repaired.zip) | 要求不变，第一次未通过，第二次通过。这两份包有工具哈希，缺少部分工具源码。 |
| [检查工具改进后再跑原程序](../../../results/2026-12-07/03-reviewed-failure.zip)和[修复版](../../../results/2026-12-07/04-reviewed-pass.zip) | 改进后的工具仍能发现原问题。两份包都保留了工具源码。 |
| [安装后检查](../../../results/2026-12-07/05-installed-pass.zip)和[文件清单](../../../results/2026-12-07/summary.json) | 安装包检查修复版，并重新读取导出的文件。 |

[首轮实验说明](../../../results/README.md)按场景列出了双方余额和流水条数。

## 2026 年 12 月 7 日，三个不同系统

- [分布式转账](../../../results/cross-domain/distributed-comparison.json)。重试引起重复扣款和收款。修复后继续处理原转账编号对应的那一笔。
- [表达式优化](../../../results/cross-domain/compiler-comparison.json)。初版改变了 1,280 个结果中的 513 个。修复后，1,280 个结果都一致。
- [Linux 内存](../../../results/cross-domain/operating_system-comparison.json)。子进程能改动父进程的页，也能写入本应只读的页。修复后，父进程的字节仍为 17，Linux 拒绝向只读页写入。

**检查工具曾经漏掉重复入账。** 收款方先收到 250，后来又把余额改回了 125。旧工具只看最后的账目，错误地给出了[通过结果](../../../results/cross-domain/initial-distributed-compensating-before-review.zip)。修正后，工具核对每个已保存时点的记录，发现了问题。两次记录之间仍可能发生观察不到的事情。可查[七轮 Linux 实验](../../../results/cross-domain/final-linux.zip)、[清单](../../../results/cross-domain/final-index.json)和[问题经过](../../../results/cross-domain/README.md)。

[首次在 Windows 安装后](../../../results/cross-domain/initial-installed-windows.zip)，启动器和服务进程的编号不同，分布式检查暂时无法判断。[修复后](../../../results/cross-domain/final-windows-reviewed.zip)能识别实际服务进程。内存实验仍需要 Linux。

## 0.3 版，导出到本机

安装包在四组实验中发现了已知缺陷，随后导出了各自的修复版。见 [Windows 演示](../../../results/product/installed-windows-demo.zip)、[Linux 实验](../../../results/product/installed-linux-domains.zip)和[文件清单](../../../results/product/manifest.json)。

调查时重现了[文件没写完就被读取](../../../results/product/readiness-counterexample.zip)的问题，但首次自动检查缺少相关记录，无法确认那次是否出于同一原因。另外还发现，[Windows 路径别名](../../../results/product/windows-path-alias-counterexample.zip)让同一个目录看起来像两个目录，[另一个测试没有命中目标文件](../../../results/product/test-injection-path-failure.zip)，预定改动根本没发生。这些失败在[当时的检查记录](../../../results/product/README.md)中仍然可查。

## 2026 年 12 月 8 日，0.4 版

[旧版曾允许未经批准修改要求](../../../results/method-controls/baseline-unauthorized-revision.zip)。程序一直输出 −2，把期望值从 42 改成 −2，原来的失败就变成了通过。[后续安装包实验](../../../results/method-controls/windows-installed-evidence.zip)检查了审批流程，拒绝重复使用旧授权，并保留原先的失败。

同一次实验还比较了重复入账的几种解释。只有完整执行的对照实验支持给出的原因。缺少记录或条件不对时，原因仍不明确。详见[检查记录](../../../results/method-controls/README.md)和[文件哈希](../../../results/method-controls/SHA256SUMS.txt)。
