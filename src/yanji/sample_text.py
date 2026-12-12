"""English display text for the exact Chinese wording in bundled samples.

Look up the full source string. Unknown or edited text stays unchanged; this
table does not translate user requirements or change stored contract content.
"""

EN_TEXT = {
    "检查一个表达式优化程序：用真实 GCC 编译并运行优化前后的程序，再与独立计算的正确结果比较。":
        "Check an expression optimizer: compile and run the original and optimized programs with real GCC, then compare them against independently calculated results.",
    "只检查 testlab-u8-ir/v1 的五个 add8(x,k)>x 表达式：x 遍历 0..255，k 取 [1,2,127,128,255]；add8 表示相加后对 256 取余，输出为真或假。":
        "Check only the five testlab-u8-ir/v1 expressions add8(x,k)>x: test every x in 0..255, with k in [1,2,127,128,255]. add8 adds modulo 256; the output is true or false.",
    "这组检查依赖运行它的主机和指定检查工具可靠；哪些读数可用于判断，由检查工具确定。":
        "These checks assume the host and selected observer are reliable. The observer decides which readings can be used to judge the result.",
    "未覆盖所有编译优化": "Does not cover every compiler optimization",
    "未覆盖所有表达式程序": "Does not cover every expression program",
    "未检查有符号整数溢出规则": "Does not check signed integer overflow rules",
    "未检查 LLVM 的 poison 或 undef": "Does not check LLVM poison or undef",
    "不证明 GCC 本身正确": "Does not prove GCC itself correct",
    "未覆盖所有硬件架构": "Does not cover every hardware architecture",
    "不能隔离恶意代码": "Does not isolate malicious code",
    "未测量能减少多少人工工作": "Does not measure how much human work is saved",
    "优化前后使用相同的 C 生成工具、同一 GCC 和编译参数、相同输入范围及运行程序；只改变待测程序对表达式所做的优化。":
        "Use the same C generator, GCC, compiler flags, input range, and runner before and after optimization. Change only how the candidate optimizes the expressions.",
    "优化程序必须接受规定的合法输入，输出格式正确的表达式，并让 GCC 成功生成保留下来的可执行文件。":
        "The optimizer must accept the specified valid input, produce correctly formatted expressions, and let GCC successfully build an executable that is retained.",
    "优化后的程序在全部 1280 个规定输入上，都必须与原表达式的独立计算结果一致。":
        "For all 1280 specified inputs, the optimized program must match the independently calculated results of the original expressions.",
    "优化后的程序在本实验选定的边界输入上，也必须与原表达式的独立计算结果一致。":
        "For the boundary inputs selected in this experiment, the optimized program must also match the independently calculated results of the original expressions.",
    "先确认未经优化的原程序在全部规定输入上，与独立计算结果一致。":
        "First confirm that the original, unoptimized program matches the independent calculation for every specified input.",
    "检查两个各自保存账目的 HTTP 服务，在回应丢失和付款服务重启后是否仍只完成一笔转账。":
        "Check whether two HTTP services, each with its own saved account state, still complete only one transfer after a lost response or a sender restart.",
    "一台主机；两个 Python HTTP 服务只监听 127.0.0.1，各用一个 SQLite 数据库；另起一个代理进程制造 HTTP 故障；转账金额为整数 125。":
        "One host; two Python HTTP services listening only on 127.0.0.1, each with a SQLite database; a separate proxy process that injects HTTP faults; an integer transfer amount of 125.",
    "未验证生产支付": "Does not test production payments",
    "未验证跨主机网络": "Does not test networks across multiple hosts",
    "未验证网络分区下的容错": "Does not test fault tolerance during network partitions",
    "未覆盖所有并发执行顺序": "Does not cover every concurrent execution order",
    "未验证调用方不重试时能否自动恢复": "Does not test automatic recovery without a caller retry",
    "未验证磁盘损坏或机器掉电后的数据保存": "Does not test whether data survives disk damage or machine power loss",
    "不能隔离恶意待测程序": "Does not isolate malicious candidate programs",
    "不证明所有分布式系统都正确": "Does not prove all distributed systems correct",
    "每个场景使用两个新数据库。转账前，检查工具直接读取数据库，确认付款方余额 1000、收款方余额 0，双方流水均为空；转账金额固定为 125。代理只在收到收款方回应后丢弃第一次回应，检查工具还要在重试前直接读到已入账的数据库。重启场景先终止付款服务，再用原数据库重启，并明确重试同一业务号。":
        "Use two fresh databases for each scenario. Before the transfer, the observer reads them directly to confirm a sender balance of 1000, a receiver balance of 0, and empty ledgers on both sides. Fix the transfer amount at 125. The proxy drops the first response only after receiving the receiver's response; before retrying, the observer must also read the committed credit directly from the database. In the restart scenario, terminate the sender, restart it with the same database, and explicitly retry the same business ID.",
    "正常转账必须成功返回 HTTP 200，付款方扣款、收款方入账和付款方确认完成都对应同一业务号与金额，且只发生一次。":
        "A normal transfer must return HTTP 200. The sender's debit, the receiver's credit, and the sender's completion confirmation must use the same business ID and amount, and each must happen only once.",
    "收款成功后，即使回应丢失，重试也不能再收一次钱或再扣一次钱，最后必须成功确认这笔转账。":
        "Once the money has been received, a lost response and retry must not cause another credit or debit. The transfer must eventually be confirmed successfully.",
    "回应丢失后，即使付款服务被终止再重启，调用方重试也只能完成原来那笔转账，不能重复扣款或收款。":
        "After a lost response, even if the sender is terminated and restarted, a caller retry must complete only the original transfer, without another debit or credit.",
    "检查本机 SQLite 转账在重复调用和故障时是否记账正确；这不是生产支付系统。":
        "Check that local SQLite transfers keep correct accounts during duplicate calls and failures. This is not a production payment system.",
    "一台主机、SQLite 数据库和两个 Python 进程；余额用整数表示，每次转账 125。":
        "One host, a SQLite database, and two Python processes. Balances are integers, and each transfer is 125.",
    "未接入真实支付机构": "Does not connect to a real payment provider",
    "未验证生产环境中的分布式支付": "Does not test distributed payments in production",
    "未覆盖所有执行先后顺序": "Does not cover every execution order",
    "不能隔离任意恶意程序": "Does not isolate arbitrary malicious programs",
    "每个场景使用新数据库，初始余额、转账金额、表结构和检查工具保持相同；只改变重复调用的先后、是否重试或是否触发数据库故障。":
        "Use a fresh database for each scenario. Keep the starting balances, transfer amount, schema, and observer fixed. Change only the order of duplicate calls, whether to retry, or whether to trigger a database failure.",
    "正常转账后，付款方扣款 125、收款方入账 125，同一业务号只留一条正确流水，数据库检查正常。":
        "After a normal transfer, the sender has been debited 125 and the receiver credited 125. The business ID has exactly one correct ledger entry, and the database integrity check succeeds.",
    "两个调用同时处理同一业务号时，仍然只能扣款和入账各一次，并只留一条正确流水。":
        "When two calls process the same business ID concurrently, there must still be only one debit, one credit, and one correct ledger entry.",
    "第一次转账成功后，即使调用方没有收到确认，再试一次也不能重复扣款或入账。":
        "After the first transfer succeeds, retrying must not repeat the debit or credit, even if the caller never received confirmation.",
    "收款更新失败时，整笔转账都要撤回：双方余额恢复原样，没有转账流水，数据库检查正常。":
        "If the credit update fails, roll back the whole transfer: restore both balances, leave no transfer entry, and keep the database integrity check successful.",
    "检查工具确实等到了两个调用都准备就绪，再让它们一起继续转账。":
        "Confirm that the observer waited for both calls to be ready before releasing them to continue the transfer together.",
    "检查工具确实观察到了预先设置的收款更新故障。":
        "Confirm that the observer actually saw the planned credit-update failure.",
    "用真实 Linux 内核检查一小段 C 内存封装代码，确认 mmap、fork 和 mprotect 的实际行为符合要求。":
        "Use a real Linux kernel to test a small C memory wrapper and check that its mmap, fork, and mprotect behavior meets the requirements.",
    "只检查记录中的一个 Linux 内核和一套 GCC；使用一页内存、一个写入的子进程，检查私有映射和只读保护。":
        "Test only the recorded Linux kernel and GCC toolchain. Use one memory page and one child writer to check private mappings and read-only protection.",
    "不证明整个操作系统正确": "Does not prove the whole operating system correct",
    "未验证 MiniLinux 内核": "Does not test the MiniLinux kernel",
    "不证明内核实现没有错误": "Does not prove the kernel implementation free of errors",
    "未覆盖所有硬件架构或执行顺序": "Does not cover every hardware architecture or execution order",
    "不能隔离恶意本机程序": "Does not isolate malicious native programs",
    "固定可信检查程序，初始字节为 17，子进程写入 99；页大小由 sysconf 读取，进程有超时限制，不生成 core dump；只改变待测代码。":
        "Keep the trusted probe fixed. Start with byte 17 and have the child write 99. Read the page size from sysconf, enforce process timeouts, and disable core dumps. Change only the candidate code.",
    "可写内存页必须能写入并读回 23，随后成功释放映射。":
        "The writable page must accept and return the value 23, then unmap successfully.",
    "子进程在私有内存页写入并读到 99 后正常退出；父进程的值仍为 17，随后成功释放映射。":
        "The child must write and read back 99 in the private page, then exit normally. The parent's value must remain 17, and the mapping must then be released successfully.",
    "只读页仍可读到 17；子进程真正尝试写入时必须收到 SIGSEGV，不能执行写入后的标记，父进程的值仍为 17，随后成功释放映射。":
        "The read-only page must still return 17. When the child actually tries to write, it must receive SIGSEGV without reaching the post-write marker. The parent's value must remain 17, and the mapping must then be released successfully.",
    "当前确实有本实验所需的 Linux 环境和 GCC。":
        "Confirm that the Linux environment and GCC required by this experiment are available.",
    "待测代码和检查程序已经成功编译，生成的可执行文件确实存在。":
        "Confirm that the candidate and probe compiled successfully and that the resulting executable exists.",
    "检查工具确实收到了子进程在两项实验中即将写入内存的标记。":
        "Confirm that the observer received the child's pre-write marker in both experiments.",
    "检查同一收款请求被重复送达时，为什么会重复入账；结论只限于本次实验。":
        "Investigate why delivering the same credit request repeatedly causes duplicate credits. The conclusion applies only to this experiment.",
    "同一个 SQLite 程序重复做两轮实验，每次金额为 7；只比较事先列出的两种解释。":
        "Run two rounds with the same SQLite program and an amount of 7 each time. Compare only the two explanations listed in advance.",
    "本实验依赖指定检查工具可靠，并能正确直接读取 SQLite 数据库。":
        "This experiment assumes the selected observer is reliable and can read the SQLite database directly and correctly.",
    "不排除所有其他原因": "Does not rule out every other cause",
    "不检查其他执行顺序和工作负载": "Does not test other execution orders or workloads",
    "不修复这个故意有缺陷的程序": "Does not repair this deliberately flawed program",
    "比较同一请求送达一次和送达两次的结果；要固定哪些条件，具体列在 experiments 中。":
        "Compare the results of delivering the same request once and twice. The experiments section lists the conditions to keep fixed.",
    "正常案例的 PASS 只表示本次故障解释符合约定；不表示软件整体正确，也不表示已经修复。":
        "PASS for the normal case means only that this diagnosis meets its agreed requirements. It does not establish overall software correctness or a completed repair.",
    "第二轮重复通知后，读到的余额必须与数据库中的实际入账记录相符。":
        "After the repeated notification in the second round, the observed balance must match the actual credit entries in the database.",
    "事先安排的四次运行都必须有实际观察记录。":
        "All four scheduled runs must have actual observation records.",
    "固定账目输入和运行环境，只比较收款请求送达一次与重复送达的结果。":
        "Keep the account inputs and runtime environment fixed. Compare only the results of delivering the credit request once versus repeatedly.",
    "只检查这个程序：同一请求重复送达后，是否重复入账并留下对应的两条入账记录。":
        "Check only this program: does repeated delivery of the same request cause duplicate credits and leave two corresponding credit entries?",
    "这个程序每收到一次相同请求，就会再入账一次。":
        "This program adds another credit each time it receives the same request.",
    "这个程序对同一请求只入账一次。":
        "This program credits the same request only once.",
}
