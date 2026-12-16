#!/usr/bin/env bash
# 双击我：起齐器官服务 + openworker-server + DSH web 并打开聊天页面。
# 用法同 scripts/xiaojie_up.sh（--no-open 可传）。
exec "$(cd "$(dirname "$0")" && pwd)/scripts/xiaojie_up.sh" "$@"
