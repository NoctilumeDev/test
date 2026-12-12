# 第一次检查转账程序

[主页](../../README.md) · [怎么看报告](reporting.md) · [核对交付](reconcile.md) · [使用说明](product.md) · [English](../en/getting-started.md)

这个示例里的程序可能对同一笔转账扣两次款。你可以看到它为什么没通过、换上修复版后结果怎样，以及最后导出了哪些文件。

## 安装并运行

准备好 Python 3.10 或更高版本。在可以安装软件包的环境中打开仓库目录，运行下面三条命令。请用一个还不存在的目录保存结果。

```console
python -m pip install .
yanji --lang zh --help
yanji --lang zh --human demo --output demo-run
```

演示在本机实际运行 SQLite 数据库检查。脚本用示例自带的修复版替换有问题的程序。整个过程不调用 AI 模型，也没有连接支付机构。

## 看看发生了什么

| 阶段 | 应该看到什么 |
| --- | --- |
| 修复前 | 本来转 125，付款方却少了 250。另一次收款失败后，付款方仍少了 125。 |
| 换成修复版后 | 按原要求重新检查，重试和故障场景都通过。之前失败的记录还在。 |
| 导出 | 验过的文件保存在 `demo-run/delivery/artifact`。没有发布到生产环境。 |

查看演示保存的汇总和导出时生成的收据。

```console
yanji explain --lang zh --input demo-run/summary.json
yanji explain --lang zh --input demo-run/delivery/receipt.json
```

收据列出了当时检查的文件。想知道导出目录里现在有什么，请直接查看 `demo-run/delivery/artifact`。想从报告查到当时的余额，见[怎么看报告](reporting.md)。

想知道收据里的字段是什么意思，可以打开[带说明的 JSON](records.md)。`original` 里保留了原来的内容。

```console
yanji records --input demo-run/delivery/receipt.json --lang zh
```

## 核对实际导出的文件

```console
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang zh
```

`--delivery` 后面填包含收据和导出文件的目录。如果不指定这个目录，验迹只核对任务内部的记录，无法说明导出目录里现在有什么。[查看具体核对内容](reconcile.md)。

## 换个程序查原因

```console
yanji --lang zh --human method-demo --output controlled-run
yanji explain --lang zh --input controlled-run/summary.json
```

这个示例换了一个程序。对照实验表明，同一请求送达两次，程序就会入账两次。“原因排查通过”说明查清了原因。程序还没修好。另有五种情况，演示实验条件不对或证据有问题时会发生什么。

## 遇到问题时

- 如果目录已存在，换个新的输出目录。后续命令里的目录名也要跟着换。
- 想看文字报告，运行 `demo` 或 `reconcile` 时加上 `--human`。`explain` 默认显示报告。`records` 始终显示 JSON。
- 看到 PENDING 时，先看缺了什么。实验可能已经跑完了。
- 如果只想看已经跑出的结果，可以直接打开[实际报告](../../results/language-review/2026-12-12/README.zh-CN.md)，不用安装。

检查自己的程序时，按[使用说明](product.md)创建任务。其他实验需要的工具和系统见[实验说明](examples/index.md)。
