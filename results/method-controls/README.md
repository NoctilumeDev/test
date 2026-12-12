# 0.4 故障原因检查与合同修改记录

日期：2026-12-08（Asia/Shanghai）。起点：`22b889931332cfaae8b07a1244b9f31261cde923`。

这次补了两件事：用条件明确的对照实验检查故障原因；修改合同前要求指定操作者逐项批准，并保留原要求和旧失败。它没有判断用户需求是否写全，也没有接管外部发布权限。方案见 [范围与错误案例](../../docs/METHOD_CONTROLS_PLAN.md)，使用方式见 [产品说明](../../docs/PRODUCT.md)。

下面是当时的检查记录。诊断通过只表示这次实验支持指定的故障解释，不表示示例程序已经修好。

## 修复前确实出现过的问题

`baseline-unauthorized-revision.zip` 保留修复前的真实运行、原合同、两次尝试和结果：算术程序实际输出 -2，原合同要求 42，因此判 FAIL；未经批准把期望改为 -2 后，同一个程序却判 PASS，并被允许导出。旧 FAIL 虽然还在，原产品却没有单独检查谁批准了合同修改。这是要修的问题，不是本轮的成功结果。

审查还发现并修复了三个问题，对应测试保留在 `tests/test_method_controls_attacks.py`：

1. 将预测结果包进另一层对象，拿同一份数据冒充支持解释的额外证据。
2. M 已发现证据对应关系或内容有问题，method 报告却仍写 SUPPORTED（解释得到支持）。
3. 两组实验的 JSON 写法不同，但读出 request 引用的实际值后，条件其实没有改变。

还保留了旧版本兼容问题：新增授权字段曾让真实 v0.3 状态在保存时触发 KeyError。修复后仍可检查原合同，但没有登记授权人的旧任务不能擅自修改合同，也不能给自己补上授权。

## 真实安装包实验

`windows-installed-evidence.zip` 来自在独立 Python 虚拟环境中安装 wheel 后，运行 `python -I scripts/run_method_controls.py`。没有从工作区导入 yanji。包内有 SQLite 数据库、实际子进程记录、实验读数、M 结果、修改提案与批准决定、旧失败、新尝试、导出的文件副本及收据。示例密钥放在外部临时目录，只供脚本模拟操作者使用，没有存入证据包。

| 案例 | M 结果 | 对故障解释的判断 | 当时是否允许导出 |
|---|---|---|---|
| 固定条件下重复通知，读取余额及同 request 的实际入账记录 | PASS | SUPPORTED | 是，仅该诊断任务 |
| 余额符合预测，但重复通知的一组还额外改变了币种 | PENDING | UNKNOWN | 否 |
| 实际没有增加通知次数 | FAIL | UNKNOWN | 否 |
| 漏掉事先安排的第二轮 | FAIL | UNKNOWN | 否 |
| 缺少支持故障解释的额外证据 | PENDING | UNKNOWN | 否 |
| 混入旧轮次的 attempt 标识 | PENDING | UNKNOWN | 否 |

这些案例中的 FAIL 表示实验没有满足合同要求，不表示已经推翻所猜测的原因。SUPPORTED 表示本次实验支持指定解释，UNKNOWN 表示还不能下结论。正常案例的 PASS 通过的是这次故障解释；示例程序仍会重复入账，不是已修好的支付产品。

同一安装包还实际检查了修改合同的完整过程：原程序 FAIL → 未经批准直接修改被拒绝 → 提交提案并逐项批准、说明理由 → 原来的通过结果不再沿用 → 修复后运行真实 SQLite 检查并得到 PASS → 导出验过的文件 → 再次使用旧审批被拒绝。单元测试还检查了删除要求、降低标准、改变 JSON 类型、换检查工具、缩小范围、错误密钥、授权过期、提案被改，以及两个修改同时试图沿用旧合同的情况。

## 安装包与复跑

`veritrail_testlab-0.4.0-py3-none-any.whl` SHA-256：

```text
2ad3502c81bfe880cfe161d4cb836a7a0a29a81b425bc84a56edb185592247c2
```

```console
python -m pip install results/method-controls/veritrail_testlab-0.4.0-py3-none-any.whl
python -I scripts/run_method_controls.py --output runs/my-method-controls
python scripts/test_all.py
```

当时源码检查仍要求保留的 39 个上游文件内容不变。Windows 和真实 WSL Linux 各运行 37 项上游 + 148 项本地测试，分别有 5 / 7 项因平台不同而跳过，其余通过，见 `windows-tests.log`、`linux-tests.log`。

提交 `fa2f47bc3da9337b864e91f0e7011fa19e886089` 的 [GitHub 双平台检查](https://github.com/NoctilumeDev/test/actions/runs/47862181332) 当时全部成功。两个平台都在安装后完成对照实验和合同修改审批；Ubuntu 还完成原有分布式、编译器、真实 Linux 内存保护的单次实验和完整交付流程。保存的结果文件编号（artifacts）为：Ubuntu `16079601312`（SHA-256 `bc9dca8a832a7ffabb5dbc6fed3a4295649f3e1e7d590c2894eca8508e61cb71`）、Windows `16079103163`（SHA-256 `412e02eafeab5e9f0fe7b8be56e736c36c24ada76e4d143f2fafcc83040fe7d8`）。这些结果只对应这个确切提交，不代表所有后续版本。

当时本地 WSL 缺少 pip/ensurepip，无法完成独立虚拟环境中的安装；没有安装系统软件来绕过，也没有把这次尝试说成安装包检查通过。Linux 安装包流程由 CI 的真实 Ubuntu runner 执行并保存结果文件。

主分支 `fef9482fdbc74fb4553d9d8f1b8cec975d08d5c0` 的首次 [复核](https://github.com/NoctilumeDev/test/actions/runs/47862736663) 有一次失败，保留在 `main-first-failure.log`。Linux 子进程测试先确认 `/proc` 中有该进程，但随后读取时进程刚好被回收，于是抛出 `ProcessLookupError`。固定条件的测试重现了 ESRCH 与 ENOENT 两种错误；修补只让这两种“进程已消失”返回 false，权限错误仍报错，产品源码和 wheel 均未修改。相关 Linux 进程测试全部通过，修复前后记录为 `procfs-race-before.log`、`procfs-race-after.log`。增加这条测试后，本地测试共 149 项（加上原 37 项上游共 186），Windows 多跳过一项只适用于 Linux 的测试。

## 这些结果不能说明什么

只检查事先列出的实验条件、轮次、可能原因和支持原因的证据。把数据写在不同字段里，不表示它们真的提供了不同依据；结果仍依赖专业检查工具正确观察。授权只能证明持有指定密钥的一方批准了这些修改，不能证明人已经读懂合同，也不能阻止拥有同一系统账户权限的程序改写主机文件或读取密钥。历史材料保留当时的版本和路径，不因移到档案目录就成为当前工作区的有效 PASS。这次也没有测量用户总共省了多少理解和检查工作。
