#!/usr/bin/env python3
"""以独立会话拉起一个命令（macOS 没有 setsid 命令的替代）。

用法：xiaojie_detach.py <logfile> -- <cmd> [args...]

子进程用 start_new_session=True 起（新会话 + 新进程组，没有控制终端），本脚本
（父）立刻退出。这样调用它的 shell / 终端 / OpenCode 退出、被 SIGTERM、整个
进程组被杀，都打不到这个子进程 —— 12-17 14:19 的就是进程组连坐（OpenCode
退，从它 shell 起的 openworker-server 被一起带走，主动 tick 停了 5 小时）。

stdout/stderr 追加进 <logfile>，stdin 接 /dev/null。成功时把子进程 PID 打到 stdout。
"""
import os
import subprocess
import sys

USAGE = "用法：xiaojie_detach.py <logfile> -- <cmd> [args...]"


def main(argv):
    if len(argv) < 4 or argv[2] != "--":
        print(USAGE, file=sys.stderr)
        return 2
    log_path = argv[1]
    cmd = argv[3:]
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    with open(log_path, "ab") as log, open(os.devnull, "rb") as devnull:
        proc = subprocess.Popen(
            cmd,
            stdin=devnull,
            stdout=log,
            stderr=log,
            start_new_session=True,
            close_fds=True,
        )
    print(proc.pid)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
