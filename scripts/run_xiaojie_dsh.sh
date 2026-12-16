#!/usr/bin/env bash
# 已废弃：保留是因为文档和习惯里还在叫这个名字。
# 现行入口是 scripts/xiaojie_dsh.sh（多了器官服务、--status、--sync-profile）。
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/xiaojie_dsh.sh" "$@"
