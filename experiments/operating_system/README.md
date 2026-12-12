# Linux 内存读写检查

这组实验用真实 Linux 内核检查一小段 C 内存代码：可写页能否正常使用，子进程写入会不会改变父进程的私有内存，只读页是否真的拒绝写入。它不创建新内核，也不证明整个操作系统正确。现有 MiniLinux 仓库、QEMU 和镜像均未修改或运行。

## 实际检查什么

初始 `candidate.c` 故意用共享映射冒充私有内存页，并在要求只读时仍保留写权限。

唯一随安装包提供的检查程序是 `src/testlab/operating_system_probe.c`。它负责实际读写内存、fork、管道标记、waitpid、读回父进程内存、禁止 core dump 以及回收子进程。待测代码只提供两个 C 操作，不能提供检查结论。检查程序与确切的待测文件一起编译，生成文件的摘要会保存。

先检查可写页是否能正常使用。再检查私有页：子进程写入 99 后，父进程的字节必须仍是 17。最后检查只读页：读取仍须成功；子进程发出“即将写入”的管道标记后，真正写入必须触发 SIGSEGV，并由检查程序的 waitpid 读到这个信号。

这些要求依据 Linux 文档中的 [mmap](https://man7.org/linux/man-pages/man2/mmap.2.html)、[mprotect](https://man7.org/linux/man-pages/man2/mprotect.2.html) 和 [waitpid](https://man7.org/linux/man-pages/man2/waitpid.2.html)。

## 运行环境和历史记录

实验只在有 GCC 的 Linux 上执行。原生 Windows 或缺少 GCC 时，观察不完整，相关结果不能用于业务判断，宿主须返回 PENDING。真实 WSL Linux 是另一个 Linux 环境，可以单独运行；检查工具不会自动切换过去。

当时的本机环境检查发现 WSL Ubuntu 24.04、Linux 6.6.114.1-microsoft-standard-WSL2、GCC 13.3.0 和 Python 3.12.3。这只是当时发现的环境，不是实验通过记录。每次实际运行都会另存内核、编译器身份、命令、原始 stdout/stderr、退出状态、二进制文件哈希、测量值、超时和清理信息。

结果依赖主机、Python 检查工具、C 检查程序、编译器及运行库和内核可靠。它不能隔离拥有同一系统权限的恶意 C 程序。检查程序会在正常结束和可处理的终止情况下回收自己创建的子进程；外层工具会在超时或取消时终止自己管理的进程组。操作系统强制终止或编译器被篡改的问题，并没有因此得到解决。
