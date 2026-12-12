# 这些示例能检查什么

[主页](../../../README.md) · [快速上手](../getting-started.md) · [怎么看报告](../reporting.md) · [历史记录](history.md) · [English](../../en/examples/index.md)

每组示例都准备了一个有已知问题的程序和一个修复版。先跑有问题的版本。如果它居然通过了，先查清工具为什么没发现问题，再看修复版的结果。

## 选一个实验

| 示例 | 重点看什么 | 适用范围 |
| --- | --- | --- |
| [本机转账](../../../experiments/ledger/README.md) | 两个调用处理同一笔转账，应该只记一笔。收款失败时，付款方应该一分不少。 | 每种情况单独用一个本地 SQLite 数据库。确认丢失由工具模拟。 |
| [分布式转账](../../../experiments/distributed/README.md) | 钱已到账，回应却丢了。重启付款服务再重试，收款方有没有多收一次？即使后来把账改回去，也要查中间记录。 | 两个 HTTP 服务和一个代理都在本机，双方各用一个数据库。 |
| [表达式优化](../../../experiments/compiler/README.md) | 用一个无符号字节保存 255 加 1 的结果，得到的是 0。若优化程序认定加完一定更大，结果就错了。把实际运行结果与独立计算的答案比较。 | 需要 GCC。五个表达式各试 256 种输入，不测速度。 |
| [内存读写](../../../experiments/operating_system/README.md) | 子进程把私有页里的值改为 99，父进程仍应读到 17。另一次写只读页时，Linux 应发出 `SIGSEGV` 信号。 | 需要 Linux 和 GCC，可在 WSL 的 Linux 环境中运行，原生 Windows 无法完成。 |

对应的验收要求保存在[本机转账](../../../src/yanji/data/ledger/contract.json)、[分布式转账](../../../src/yanji/data/distributed/contract.json)、[表达式优化](../../../src/yanji/data/compiler/contract.json)和[内存读写](../../../src/yanji/data/operating_system/contract.json)各自的合同里。结果只适用于当时检查的文件、场景和环境。

## 在本机试一次转账

在仓库根目录运行 `python -m pip install .` 安装软件包。每次运行都换一个还不存在的输出目录。

```console
yanji --lang zh --human demo --output demo-run
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang zh
```

[快速上手](../getting-started.md)介绍脚本如何换上修复版、文件最后导出到哪里。也可以直接[对照报告和原始记录](../../../results/language-review/2026-12-12/README.zh-CN.md)。

## 跑其他三组实验

只运行两个服务之间的转账实验，再核对交付记录。

```console
python -I scripts/run_product_domains.py --output runs/services --domains distributed
yanji --store runs/services/distributed/host reconcile --task distributed --delivery runs/services/distributed/delivery --human --lang zh
```

在装有 GCC 的 Linux 上，可以一次跑完分布式转账、表达式优化和内存读写三组实验。

```console
python -I scripts/run_product_domains.py --output runs/domains
```

脚本会检查有问题的版本是否未通过、修复版是否通过，以及验过的文件能否导出。缺少编译器或系统不支持时，验迹可能暂时无法判断，脚本也会停下。不能只看脚本停了就断定程序有错。

汇总结果在 `runs/domains/summary.json`。想看某一轮，比如编译器的检查详情，把下面的 `ATTEMPT_DIR` 换成 `runs/domains/compiler/host/compiler/attempts/` 下的某个检查目录。

```console
yanji explain --lang zh --attempt ATTEMPT_DIR --details
```

## 只查原因，暂不修复

```console
yanji --lang zh --human method-demo --output controlled-run
```

同一请求在一组中送达一次，在另一组中送达两次。程序会不会多记一笔？[报告指南](../reporting.md)说明为什么排查通过了，程序仍有问题。[历史记录](history.md)里还能看到缺少证据、未授权修改和检查工具漏掉重复入账的案例。
