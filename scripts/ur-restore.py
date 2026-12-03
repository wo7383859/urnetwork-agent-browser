#!/usr/bin/env python3
"""ur-restore.py — 暖機完成後，把 Chrome proxy 設回 URnetwork session 的值。

背景：新 session 建好後約 10 分鐘才開始轉送流量，暖機期間擴充功能的
健康檢查會失敗，自動 fallback、把 proxy 還原成本機轉發代理。fallback
不會撤銷 session，但瀏覽器就不再走 UR 出口。等暖好之後，用這個腳本把
proxy 設回 session 的值，擴充功能驗證「現行 proxy 與 session 一致」後
就不會再清掉它（2026-11-17 實測：設回後 60 秒以上未被清，瀏覽正常）。

用法：python3 ur-restore.py
（須在擴充功能已連線、且 curl 已驗證代理暖好的狀態下跑。
暖機驗證：curl --proxy https://<host>:<port> --resolve "<host>:<port>:127.0.0.1"
--proxy-insecure https://api.ipify.org ，轉發器須先用 ur-connect.py 對準。）

流程：
1. 經 CDP 找擴充功能的 service worker；MV3 的 service worker 閒置約
   30 秒就會停掉，找不到時先開彈窗頁把它喚醒再重試。
2. 讀 chrome.storage.local 的 bridge_session
   （proxyHost、httpsProxyPort、signedProxyId）。
3. 代理主機 = signedProxyId 小寫 + "." + proxyHost，port = httpsProxyPort。
4. chrome.proxy.settings.set 設回固定代理，bypass 清單照擴充功能原值。
5. 讀回設定驗證。

前置：pip install --break-system-packages --user websocket-client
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


def sw_connection():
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
    return websocket.create_connection(sw["webSocketDebuggerUrl"], timeout=15)


def evaluate(ws, mid, expression):
    res = call_ws(
        ws, mid, "Runtime.evaluate",
        {"expression": expression, "awaitPromise": True, "returnByValue": True},
    )
    return res["result"]["result"]["value"]


def main():
    ws = sw_connection()
    if ws is None:
        sys.exit(1)
    try:
        call_ws(ws, 1, "Runtime.enable")
        raw = evaluate(
            ws, 2,
            "new Promise(r=>chrome.storage.local.get('bridge_session', s=>r(JSON.stringify(s))))",
        )
        session = json.loads(raw).get("bridge_session") or {}
        proxy_host = session.get("proxyHost")
        proxy_port = session.get("httpsProxyPort")
        token = session.get("signedProxyId")
        if not (proxy_host and proxy_port and token):
            print("bridge_session 裡沒有完整的 session 資料（擴充功能連線了嗎？）")
            sys.exit(1)
        host = token.lower() + "." + proxy_host
        cluster = proxy_host.split(".")[0]  # 如 crisp
        print(f"session 代理：https://{host}:{proxy_port}")

        # 檢查現行 proxy 是否已經是這個 session 的值
        cur = json.loads(evaluate(
            ws, 3,
            "new Promise(r=>chrome.proxy.settings.get({incognito:false}, s=>r(JSON.stringify(s))))",
        ))
        cur_proxy = (cur.get("value") or {}).get("rules", {}).get("singleProxy") or {}
        if cur_proxy.get("host") == host and cur_proxy.get("port") == proxy_port:
            print("現行 proxy 已經是這個 session 的值，不用重設。")
            return

        bypass = ["localhost", "127.0.0.1", "<local>",
                  "api.bringyour.com", f"api.{cluster}.bringyour.com"]
        value = {
            "mode": "fixed_servers",
            "rules": {
                "singleProxy": {"scheme": "https", "host": host, "port": proxy_port},
                "bypassList": bypass,
            },
        }
        expr = (
            "new Promise(r=>chrome.proxy.settings.set({value: %s}, ()=>r('ok')))"
            % json.dumps(value)
        )
        evaluate(ws, 4, expr)
        # 讀回驗證
        back = json.loads(evaluate(
            ws, 5,
            "new Promise(r=>chrome.proxy.settings.get({incognito:false}, s=>r(JSON.stringify(s))))",
        ))
        back_proxy = (back.get("value") or {}).get("rules", {}).get("singleProxy") or {}
        if back_proxy.get("host") == host and back_proxy.get("port") == proxy_port:
            print(f"已設回 UR 代理：https://{host}:{proxy_port}")
            print("開 https://api.ipify.org 驗證出口 IP 應已變成美國住宅 IP。")
        else:
            print("設回後讀回的值不符，擴充功能可能又清掉了它，請檢查。")
            sys.exit(1)
    finally:
        ws.close()


if __name__ == "__main__":
    main()
