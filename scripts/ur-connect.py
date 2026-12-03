#!/usr/bin/env python3
"""ur-connect.py — 把 ur-chain 轉發器對準擴充功能目前的 UR 代理 session。

用法：python3 ur-connect.py
（須在 agent-browser 已啟動、擴充功能已連線的狀態下跑。）

流程：
1. 經 CDP 問擴充功能 service worker 目前的 chrome.proxy.settings。
2. 若 proxy 是 <token>.crisp.bringyour.com:<port>，就把 ur-chain.js
   重起成對準該 host:port（舊的先殺掉）。
3. 若 proxy 不是 UR 代理（例如擴充功能 fallback 回本機轉發代理），
   只回報、不動轉發器。

前置：Chrome 須以 --host-resolver-rules=MAP *.bringyour.com 127.0.0.1
啟動（./ab 啟動器已帶），否則 Chrome 不會把代理主機連到本機轉發器。
（規則必須是 *.bringyour.com 通配：cluster 名稱每次連線都可能變，
實測有 crisp、fireside，只寫某個 cluster 下次就失效。）
"""
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.expanduser("~/.local/lib/python3.12/site-packages"))
import websocket  # noqa: E402  (pip install --user websocket-client)

HERE = os.path.dirname(os.path.abspath(__file__))
AB = os.path.join(os.path.expanduser("~/workspace/tools/agent-browser"), "ab")
EXT_DIR = os.path.expanduser("~/workspace/tools/agent-browser/extensions/urnetwork")


def cdp_url():
    out = subprocess.run([AB, "get", "cdp-url"], capture_output=True, text=True)
    return out.stdout.strip()  # ws://127.0.0.1:<port>/devtools/browser/<uuid>


def cdp_port(url):
    return int(url.split(":")[2].split("/")[0])


def call_ws(ws, mid, method, params=None):
    p = {"id": mid, "method": method}
    if params:
        p["params"] = params
    ws.send(json.dumps(p))
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == mid:
            return m


def extension_id():
    # 未打包擴充功能的 ID 由路徑衍生：SHA256 路徑後，取前 32 個 hex 字元，
    # 每個 nibble 對應字母 a-p。與 Chrome 算出來的 ID 一致（已驗證）。
    h = hashlib.sha256(EXT_DIR.encode()).hexdigest()
    return "".join(chr(ord("a") + int(c, 16)) for c in h[:32])


def find_sw(port):
    targets = json.load(
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10)
    )
    sws = [
        t
        for t in targets
        if t.get("type") == "service_worker"
        and "chrome-extension://" in t.get("url", "")
        and "service-worker-loader.js" in t.get("url", "")
    ]
    return sws[0] if sws else None


def wake_sw(url):
    # 開彈窗頁喚醒 service worker（MV3 的 SW 閒置約 30 秒就會停掉）。
    ws = websocket.create_connection(url, timeout=15)
    try:
        popup = f"chrome-extension://{extension_id()}/src/popup/index.html"
        call_ws(ws, 1, "Target.createTarget", {"url": popup})
    finally:
        ws.close()
    time.sleep(3)


def get_proxy_settings():
    url = cdp_url()
    port = cdp_port(url)
    sw = find_sw(port)
    if sw is None:
        print("service worker 已休眠，正在喚醒……")
        for _ in range(3):
            wake_sw(url)
            sw = find_sw(port)
            if sw:
                break
    if sw is None:
        print("找不到 URnetwork 擴充功能的 service worker（瀏覽器開了嗎？擴充功能載入了嗎？）")
        return None
    ws = websocket.create_connection(sw["webSocketDebuggerUrl"], timeout=15)
    try:
        call_ws(ws, 1, "Runtime.enable")
        expr = "new Promise(r=>chrome.proxy.settings.get({incognito:false}, s=>r(JSON.stringify(s))))"
        res = call_ws(
            ws,
            2,
            "Runtime.evaluate",
            {"expression": expr, "awaitPromise": True, "returnByValue": True},
        )
        return json.loads(res["result"]["result"]["value"])
    finally:
        ws.close()


def own_ancestors():
    # 本進程＋所有祖先的 PID（用來排除誤殺：呼叫者的 shell 指令裡可能
    # 剛好含有 pkill 的 pattern 字串）。
    pids = set()
    pid = os.getpid()
    while pid and pid > 1:
        pids.add(pid)
        try:
            with open(f"/proc/{pid}/status") as f:
                for line in f:
                    if line.startswith("PPid:"):
                        pid = int(line.split()[1])
                        break
                else:
                    break
        except (FileNotFoundError, ValueError):
            break
    return pids


def pkill_exact(pattern):
    # 只殺「不是自己祖先」的符合進程。
    out = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True)
    skip = own_ancestors()
    for line in out.stdout.split():
        try:
            pid = int(line)
        except ValueError:
            continue
        if pid in skip:
            continue
        try:
            os.kill(pid, 15)
        except ProcessLookupError:
            pass


def stop_chain():
    # 先按 PID 檔停（精確）；再用完整路徑清殘留（排除祖先進程）。
    # 注意：不要用 pkill -f "node ur-chain.js"——node 進程的 cmdline 是
    # 完整路徑（node /.../ur-chain.js），該 pattern 對不上它，反而可能
    # 殺掉 cmdline 裡剛好含有這段文字的其他進程（2026-11-17 實測踩過
    # 兩次：一次殺掉自己的 shell、一次重起根本沒生效）。
    pid_file = os.path.join(HERE, "ur-chain.pid")
    try:
        with open(pid_file) as f:
            pid = int(f.read().strip())
        os.kill(pid, 15)
        for _ in range(30):
            time.sleep(0.1)
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
        else:
            os.kill(pid, 9)
    except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError):
        pass
    full = os.path.join(HERE, "ur-chain.js")
    pkill_exact("node " + full)
    time.sleep(1)


def restart_chain(host, port):
    stop_chain()
    log = open(os.path.join(HERE, "ur-chain.log"), "a")
    env = dict(os.environ, UR_TARGET_HOST=host, UR_TARGET_PORT=str(port))
    proc = subprocess.Popen(
        ["node", os.path.join(HERE, "ur-chain.js")],
        stdout=log, stderr=subprocess.STDOUT, env=env,
        start_new_session=True,
    )
    with open(os.path.join(HERE, "ur-chain.pid"), "w") as f:
        f.write(str(proc.pid))
    time.sleep(2)
    if proc.poll() is not None:
        print(f"ur-chain 啟動失敗（exit {proc.returncode}），看 {os.path.join(HERE, 'ur-chain.log')}")
        sys.exit(1)
    print(f"ur-chain 已重起：127.0.0.1:{port} -> {host}:{port} (pid {proc.pid})")


def main():
    settings = get_proxy_settings()
    if settings is None:
        sys.exit(1)
    value = settings.get("value") or {}
    rules = value.get("rules") or {}
    proxy = rules.get("singleProxy") or {}
    host, port = proxy.get("host"), proxy.get("port")
    print(f"目前 Chrome proxy：{proxy.get('scheme')}://{host}:{port}")
    # session 代理主機是 <token>.<cluster>.bringyour.com，cluster 會變
    # （實測有 crisp、fireside），所以只認 *.bringyour.com 後綴。
    if host and host.endswith(".bringyour.com"):
        restart_chain(host, port)
    else:
        print("目前不是 UR 代理（擴充功能可能已 fallback 或未連線），轉發器不動。")


if __name__ == "__main__":
    main()
