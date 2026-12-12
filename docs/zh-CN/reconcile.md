# 核对验收和交付记录

[English](../en/reconcile.md) · [中文主页](../../README.md) · [开始使用](getting-started.md) · [查看 JSON](records.md)

**验收没通过，文件却导出了？** 先查三件事。验迹当时判了什么？交付系统收到什么？目标目录里实际有什么？

`reconcile` 只读记录，列出相互矛盾或还查不清的地方。它不改变验收结果，不批准或阻止交付。怎么处理由你决定。**退出码为 0 只表示报告已生成。即使发现问题，也能正常生成报告。**

## 跑一次

先按[入门示例](getting-started.md)运行转账演示。下面这条命令会核对任务记录，还会打开你指定的导出目录。

```console
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang zh
```

- `--delivery` 后面填包含 `receipt.json` 和 `artifact/` 的目录。交付过多次，可以为每个目录各写一次 `--delivery`。路径要和当时登记的导出位置相同。把文件复制到别处再指定副本，查不到原来那个位置的情况。
- 省略 `--delivery` 时只查任务内部的记录，**没查实际导出目录**。收据里写着某个路径，也不能据此断定文件还在那里。
- 加 `--details` 查看详细记录。去掉 `--human` 可读完整 JSON。
- 这是生成报告时的情况。文件有变化后请重新运行。

```console
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang zh --details
yanji --store demo-run/host reconcile --task demo --lang zh
```

## 怎么理解结果

| 看到什么 | 可以确定什么 |
| --- | --- |
| 验迹判定失败，任务记录也写着失败 | 程序没通过这次验收，两份记录在这一点上对得上。 |
| 验迹写着失败，交付系统收到的却是通过 | 两边的记录对不上。还不知道哪一步出了问题，也不知道是否有人故意改动。 |
| 收到的结果是通过，导出却报错 | 通过检查和成功交付是两件事。看导出记录，再查目标目录。 |
| 实际文件和验收时的文件不同 | 这次读到的文件和当时检查的文件不同。还需要查什么时候、为什么变了。 |
| 没找到验迹的原始结果 | 无法判断它和交付系统收到的结果是否一致。不能拿收到的结果补填原件。 |

同一轮验收可以对应多次交付。按交付编号逐次查，别拿上次收到的结果解释这次导出。早先失败、修改后通过，两次检查都要保留。

两份记录的哈希可能都正确，里面的结论却不同。[查看哈希存在哪里、能查出什么](records.md#文件改过吗为什么哈希相符结果却对不上)。

## 自己查原件

在演示的 `demo-run/host/demo/` 下找对应目录。以下的“轮次”和“交付编号”代表你这次运行生成的目录名。

| 位置 | 查什么 |
| --- | --- |
| `attempts/轮次/` | 这次的要求、工具、待查文件和观察结果。对照 `acceptance/acceptance-report.json`、`result.json` 和 `receipt.json`。 |
| `agent-runs/` | 本机保存的 Agent 请求和回应。演示使用脚本。 |
| `deliveries/交付编号/request.json` | 请求导出到哪里，关联哪次检查。 |
| `deliveries/交付编号/source/acceptance-report.json` | 交付前重新检查时，验迹写下的原始结果。 |
| `deliveries/交付编号/received.json` | 交付系统收到的结果。 |
| `deliveries/交付编号/receipt.json` | 当时准备导出的文件。单凭这份收据还不能确认已经交付。 |
| `deliveries/交付编号/outcome.json` | 交付系统记下的导出结果。 |

有些交付在复查前已经停止，后面的文件可能没有生成。旧版任务也可能缺少逐次交付记录。要查实际导出的收据和文件，另看 `demo-run/delivery/receipt.json` 和 `demo-run/delivery/artifact/`。可以直接打开原件，也可以用[带字段说明的 JSON 视图](records.md)。

这些记录由本机的不同步骤分别写入，仍可能受同一账户控制。本地记录无法证明云端沙箱记录了每个动作，也无法排除所有文件被一起改写的情况。

## 怎么检查对账工具本身

先看报告时间和检查范围。查 JSON 时，`generated_at` 是报告生成时间，`scope` 和 `progress` 说明查了哪些内容、查到哪里。看 `findings` 和 `limits` 了解发现的问题和还不能确定的事。然后挑一轮验收和一次交付，对照上表直接查原件。

要重现已知问题，在同一环境安装当前代码后，从仓库根目录运行以下测试。测试在临时目录里操作。

```console
python -m unittest discover -s tests -p test_delivery_trace.py -v
python -m unittest discover -s tests -p test_attempt_review.py -v
python -m unittest discover -s tests -p test_delivery_review.py -v
```

1. [交付时的记录](../../tests/test_delivery_trace.py)刻意让验迹判失败、交付系统却收到通过。测试检查错误程序确实被导出，且两边仍分别保留当时的结果。
2. [验收记录核对](../../tests/test_attempt_review.py)检查缺失的原始报告、被删减的检查项和正常保留的失败记录。程序本身没通过，不能因此误报记录有冲突。
3. [交付记录核对](../../tests/test_delivery_review.py)分别检查两种错误。一种是验迹判失败，交付系统却收到通过，导出的仍是验过的那个文件。另一种是两边都记着通过，但目标目录里的文件变了。

这些测试只能说明工具在这些例子里的表现。你仍然可以跳过报告，直接核实原件。
