# 0.4 实验比较与修订授权验证

日期：2026-12-08（Asia/Shanghai）。起点：`22b889931332cfaae8b07a1244b9f31261cde923`。

本轮只补控制变量/有界诊断、合同修订授权/承诺继承。不实现需求充分性判断或外部发布权限接管。方案见 [范围与反例](../../docs/METHOD_CONTROLS_PLAN.md)，使用方式见 [产品说明](../../docs/PRODUCT.md)。

## 保留的修前反例

`baseline-unauthorized-revision.zip` 保留真实修前执行、原合同、两个尝试和裁决：算术程序实际输出 -2，原合同要求 42，判 FAIL；未经授权把期望改为 -2 后，同一候选判 PASS 并取得交付资格。旧 FAIL 虽仍在，原产品没有独立修订授权。这是修复对象，不是本轮的成功结果。

独立审查还发现并修复三项新协议缺口，反例保留在 `tests/test_method_controls_attacks.py`：

1. 用预测结果的父对象重包装同一数据，冒充额外机制证据。
2. M 证据身份完整性失败时，method 报告仍标 SUPPORTED。
3. 干预前后 JSON 写法不同，但 request 引用解析后实际值相同。

此外保留了真实 v0.3 状态形状的兼容反例：新增授权字段曾使旧状态保存触发 KeyError；修后原合同仍可验收，禁止无授权修订和自增授权。

## 真实安装包实验

`windows-installed-evidence.zip` 来自隔离 venv 内安装 wheel 后，以 `python -I scripts/run_method_controls.py` 运行。没有从工作区导入 yanji。包含 SQLite 数据库、实际子进程、实验事实、M 裁决、授权提案与决定、旧失败、新尝试、导出快照与收据。示例密钥在外部临时目录，仅作为脚本化操作者的测试凭据，未保留在证据包中。

| 案例 | M 裁决 | 有界诊断主张 | 交付资格 |
|---|---|---|---|
| 固定条件下重复通知，读取余额及同 request 的实际入账记录 | PASS | SUPPORTED | 是，仅该诊断任务 |
| 余额符合预测，但干预臂额外改变币种 | PENDING | UNKNOWN | 否 |
| 实际没有增加通知次数 | FAIL | UNKNOWN | 否 |
| 漏掉预注册第二轮 | FAIL | UNKNOWN | 否 |
| 缺少额外机制证据 | PENDING | UNKNOWN | 否 |
| 混入旧 attempt 标识 | PENDING | UNKNOWN | 否 |

M 的 FAIL 表示合同的必要条件不满足；坏实验不会据此自动反驳原因。正常诊断 PASS 验收的是对故障的限定解释，示例候选仍是刻意非幂等的程序，不是已修复的支付产品。

同一安装包还实跑完整修订链：原候选 FAIL → 未授权直接修改拒绝 → 提案及逐项理由授权 → 旧资格失效 → 修复后真实 SQLite 复验 PASS → 导出验过的快照 → 重放旧审批拒绝。单元反例另外覆盖删除义务、降低阈值、改变 JSON 类型、换检查工具、缩小范围、错误密钥、过期、改提案及并发使用旧基线。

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

源码校验仍要求抽取的 39 个上游文件字节不变。Windows 和真实 WSL Linux 完整回归各为 37 项上游 + 148 项本地测试，分别有 5 / 7 项平台跳过，其余通过，见 `windows-tests.log`、`linux-tests.log`。

提交 `fa2f47bc3da9337b864e91f0e7011fa19e886089` 的 [GitHub 双平台验收](https://github.com/NoctilumeDev/test/actions/runs/47862181332) 已全部成功。两个平台都完成安装后的受控实验和授权修订，Ubuntu 还完成原有分布式、编译器、真实 Linux 内存保护的单次实验和完整交付流程。保留 artifacts：Ubuntu `16079601312`（SHA-256 `bc9dca8a832a7ffabb5dbc6fed3a4295649f3e1e7d590c2894eca8508e61cb71`）、Windows `16079103163`（SHA-256 `412e02eafeab5e9f0fe7b8be56e736c36c24ada76e4d143f2fafcc83040fe7d8`）。这是这次确切提交的资格记录，不代表所有未来版本。

本地 WSL 缺少 pip/ensurepip，隔离 venv 安装尝试被环境阻断，未安装系统软件绕过，也没有把此尝试称为安装包验证通过。Linux 安装包流程由 CI 的真实 Ubuntu runner 执行并保留 artifacts。

主分支 `fef9482fdbc74fb4553d9d8f1b8cec975d08d5c0` 的首次 [复核](https://github.com/NoctilumeDev/test/actions/runs/47862736663) 保留了一次失败，见 `main-first-failure.log`。Linux 子进程测试辅助函数在 `/proc` 检查存在后、读取中遇到进程被回收，抛出 `ProcessLookupError`。确定性反例同时复现 ESRCH 与 ENOENT；修补只让这两种“进程已消失”返回 false，权限错误仍抛出，生产源码和 wheel 均未修改。相关 Linux 进程测试全通过，修前/修后记录为 `procfs-race-before.log`、`procfs-race-after.log`。新增这一条回归后，本地测试分母为 149（加上原 37 项上游共 186），Windows 多一项 Linux 专属跳过。

## 剩余边界

只检查预注册的控制量、轮次、候选解释及机制判据。不同字段不是语义正确性的证明；可信领域工具仍须提供有效观察。授权证明持有既定密钥的一方批准确切变化，不证明自然人读懂合同，也不防同系统账户任意读写宿主或密钥。历史证据保留其原坐标，不能因为移到档案目录就当作当前工作区的有效 PASS。没有测量总认知成本收益。
