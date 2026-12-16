# 小桔迁移 · 可复现基线

生成时间：2026-12-16 16:53:42 CST

本文件由 `scripts/xiaojie_pin.sh` 生成，不手改。

### dsh 版本

```
$ /Users/xiaocheng/.npm-global/bin/dsh --version
0.2.1-rc.2
```

### dsh 路径

```
$ command -v /Users/xiaocheng/.npm-global/bin/dsh
/Users/xiaocheng/.npm-global/bin/dsh
```

### dsh 安装位置与时间

```
$ ls -ld /Users/xiaocheng/.npm-global/lib/node_modules/@deepseek-ai/dsh/lib
drwxr-xr-x@ 10 xiaocheng  staff  320 Oct 17 22:06 /Users/xiaocheng/.npm-global/lib/node_modules/@deepseek-ai/dsh/lib
```

### node（PATH 顺序）

```
$ which -a node
/Users/xiaocheng/.local/bin/node
/usr/local/bin/node
```

### node 版本（当前 shell 实际使用的那个）

```
$ node -v
v22.23.1
```

### 三份 node 逐一实测

```
/Users/xiaocheng/.local/bin/node → v22.23.1
/usr/local/bin/node → v24.13.1
/Users/xiaocheng/.hermes/node/bin/node → v22.23.1
```

### python

```
$ .venv/bin/python -V
Python 3.12.13
```

### pytest

```
$ .venv/bin/python -m pytest --version
pytest 9.1.1
```

### git 分支

```
$ git rev-parse --abbrev-ref HEAD
feat/xiaojie-brain-dsh
```

### git HEAD

```
$ git rev-parse HEAD
a03a974786249ba33369ad29317ae253066cd560
```

### dsh preset 快照（升级 diff 的基准）

```
$ ls -l /Users/xiaocheng/.npm-global/lib/node_modules/@deepseek-ai/dsh/node_modules/@deepseek-ai/dsh-web-app/presets
total 56
-rw-r--r--@ 1 xiaocheng  staff  7406 Oct 17 22:06 cordis.patch.yml
-rw-r--r--@ 1 xiaocheng  staff  3724 Oct 17 22:06 minimal.patch.yml
-rw-r--r--@ 1 xiaocheng  staff  6985 Oct 17 22:06 ptc.patch.yml
-rw-r--r--@ 1 xiaocheng  staff  6799 Oct 17 22:06 standard.patch.yml
```

## 升级时怎么用

1. 升级前后各跑一次本脚本，diff 两份基线。
2. 先看 `dsh 版本` 与 `node 版本` 是否同时变了——只变一个更容易归因。
3. `presets/` 的 mtime 变了，说明上游改了标准插件列表，必须同步我们的 patch。
4. 跑 `scripts/xiaojie_gate.sh` 全绿，再谈升级完成。
