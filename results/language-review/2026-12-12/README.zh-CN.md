# 12 月 12 日实测，转账程序和交付记录

[主页](../../../README.md) · [怎么看报告](../../../docs/zh-CN/reporting.md) · [查看每份报告的哈希](checks.json) · [English](README.md)

**本来转 125，付款方却少了 250。** 另一次收款失败后，付款方仍少了 125。换成示例里的修复版后，原来的 6 项要求全部通过。两次实验都在本机 SQLite 上运行，没接真实支付机构。

| 读报告 | 这次查到了什么 | 逐项看依据 |
| --- | --- | --- |
| [修复前](zh/fail.txt) | 4 项通过，2 项失败。同一笔请求留下两条流水。 | [金额、要求和记录位置](zh/fail-details.txt) |
| [修复后](zh/pass.txt) | 6 项通过。重试只扣一次，收款失败时余额没变。 | [逐项检查](zh/pass-details.txt) |
| [缺少证据](zh/pending.txt) | 实验运行结束。87 项中有 20 项还无法判断，不能确认原因。 | [缺少哪些记录](zh/pending-details.txt) |
| [原因排查通过](zh/diagnosis.txt) | 对照实验支持一种解释。程序仍有问题。 | [比较了哪些解释](zh/diagnosis-details.txt) |

## 交付时出了什么问题？

| 这次做了什么 | 验迹判定 | 交付端收到 | 导出目录里的文件 |
| --- | --- | --- | --- |
| [正常交付](zh/normal.txt) | PASS | PASS | 与验过的版本相同 |
| [故意改掉传给交付端的结果，E04](zh/e04.txt) | FAIL | PASS | 仍是没通过的那一份，已经导出 |
| [只替换已导出的文件，E13](zh/e13.txt) | PASS | PASS | 与验过的版本不同 |

E04 的两份文件各自符合交付结束时保存的哈希，但里面的结论不同。E13 两份结论一致，只有检查实际文件才能发现变化。[对账工具](../../../docs/zh-CN/reconcile.md)列出差异，不能阻止导出或撤回文件。原因已知，因为实验刻意制造了故障。真实排查时不能凭差异认定是谁修改了记录。

## 自己复查

在仓库根目录打开已安装验迹的 Python 环境。下面两条命令各用两个新目录。第一条保存报告和转账实验，第二条保存交付实验。

```console
python -I -X utf8 results/language-review/2026-12-12/run_checks.py --workspace checks-run --evidence checks-review
python -I -X utf8 results/language-review/2026-12-12/run_reconciliation.py --workspace delivery-run --evidence delivery-review
```

打开各自的 `summary.json` 看本次结果，原始文件保存在对应的 `raw-runs.zip`。每次运行都会产生新时间和编号。分享原件前检查其中的本机路径。这里发布的 22 份文字报告取自同一次安装后的两组实验，路径指向各自当时的实验目录。

Windows 本机运行了 55 条报告命令和 22 条交付实验命令。读报告前后，两组各 1,256 和 554 个文件的内容和修改时间均未变化。37 项上游测试全部通过，本仓库 246 项中 240 项通过，6 项需要 Linux，已跳过。没有接入模型厂商和云端沙箱，也没有让独立读者试读。
