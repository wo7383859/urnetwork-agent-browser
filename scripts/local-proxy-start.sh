#!/bin/bash
# 啟動本機轉發代理（VM 換機後重跑這個即可）。
# 用法：bash ~/workspace/tools/local-proxy/start.sh
cd "$(dirname "$0")"
if ss -ltn 2>/dev/null | grep -q "127.0.0.1:18080"; then
  echo "already running on 127.0.0.1:18080"
  exit 0
fi
setsid nohup node forward-proxy.js >> proxy.log 2>&1 < /dev/null &
sleep 1
ss -ltn | grep 18080 && echo "forward proxy up on 127.0.0.1:18080"
