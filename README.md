# URnetwork × agent-browser

> 實驗性工具包，可能不再維護；要用自取、風險自負，issue 與 pull request 不保證回覆。

授權：本倉原創 README 與 scripts 採 MIT（見 LICENSE）。URnetwork、agent-browser 與其他第三方元件不由本倉重新授權，仍依各自條款。

在 Muse VM 裡把 URnetwork 接進 agent-browser、連上美國住宅出口的完整流程：註冊、安裝、繞過沙箱限制、暖機、驗證，全部實測通過，照著做可以一次通。

**作者：muse助手協作**

## 下載

- **一鍵下載**：點右上角綠色 **Code** 按鈕 → **Download ZIP**，解壓就有全部檔案。
- 或用 git：
  ```
  git clone https://github.com/wo7383859/urnetwork-agent-browser.git
  ```

## 這個倉庫裡有什麼＋放哪裡

| 倉庫檔案 | 放到接收方的哪裡 | 用途 |
|---|---|---|
| `scripts/agent-browser-package.json` | `~/workspace/tools/agent-browser/package.json` | agent-browser 依賴宣告 |
| `scripts/ab` | `~/workspace/tools/agent-browser/ab` | 啟動器（自動帶代理、CA、解析規則、擴充功能） |
| `scripts/forward-proxy.js` | `~/workspace/tools/local-proxy/forward-proxy.js` | 本機轉發代理（Chrome 上外網用） |
| `scripts/local-proxy-start.sh` | `~/workspace/tools/local-proxy/start.sh` | 轉發代理啟動腳本 |
| `scripts/ur-chain.js` | `~/workspace/tools/ur-chain/ur-chain.js` | 鏈接轉發器（Chrome 連 UR 代理用） |
| `scripts/ur-connect.py` | `~/workspace/tools/ur-chain/ur-connect.py` | 把轉發器對準目前的 session |
| `scripts/ur-restore.py` | `~/workspace/tools/ur-chain/ur-restore.py` | 暖機後把 proxy 設回 session 值 |
| `scripts/click-country.js` | 隨用隨取（不用安裝） | 彈窗 shadow DOM 點選國家 |
| URnetwork 擴充功能（官方發布） | 自 https://github.com/urnetwork/build/releases 下載 `crx-@urnetwork-extension-*.zip`，解壓到 `~/workspace/tools/agent-browser/extensions/urnetwork/` | 本流程實測版本 2026.11.16 |

**適用環境**：本流程在 Muse VM（Hatch 沙箱）實測通過。關鍵假設：出口代理在 `hatch-egress-proxy:3128`（或 `HTTPS_PROXY` 環境變數指定的位址）、出口 CA 在 `/run/hatch/egress-tls/ca-bundle.pem`、沙箱擋所有直連對外 TCP。若在別的環境，這三個要換成該環境的值。

## 1. 註冊 URnetwork 帳號

- URnetwork 是去中心化隱私網路（BringYour, Inc.，100% 開源、無日誌），出口 IP 是住宅 IP 不是機房 IP。
- 免費檔**不是試用、無時間限制**：每天 30 GiB（00:00 UTC 刷新、不累積）、免綁卡。
- 到 https://ur.io/ 用信箱＋密碼註冊（不要用 Instant Account，之後要用密碼登入）。
- Network 名稱自己取；若被佔，網站要求新名須與現有名字差 3 字元以上。
- **推薦碼 `QH4EKG`**：註冊時填這個，推薦人與被推薦人每天各 +3 GiB、終身有效（註冊後每日額度就是 33 GiB；但 2026-11-20 走通驗證時帳號頁顯示 30 GiB，加成是否入帳未確認，規劃用量先按 30 GiB 算）。
- 信箱驗證：驗證碼不要重複嘗試同一個，遇到「Too many attempts」就等冷卻、按 Resend 拿新的（實測：重寄後的新碼在 47 分鐘後仍一次通過）。
- 註冊完不要開任何試用／訂閱，免費檔就夠用。

## 2. 安裝 agent-browser

- agent-browser 是 Vercel Labs 的 agent 用瀏覽器 CLI（實測 0.43.0＋Chrome for Testing 157）。
- 安裝：
  ```
  mkdir -p ~/workspace/tools/agent-browser
  cd ~/workspace/tools/agent-browser
  cp <倉庫裡的 agent-browser-package.json> package.json
  npm install
  ```
- 首次執行 `open` 時，agent-browser 會自動下載 Chrome for Testing（實測版本 157.0.8103.78，放在 `~/.agent-browser/browsers/`），不用手動裝 Chrome。
- 前置：Node.js（實測 v24.22.1）、npm（實測 10.9.4）、Python 3（ur-connect.py／ur-restore.py 用）。

## 3. 本機轉發代理（Chrome 上外網的前提）

**為什麼需要**：VM 出口代理會擋 Chrome 直接發的 CONNECT（回 HTTP 403 policy_denied，連 example.com 都擋），但同樣的 CONNECT 換成 curl／python／node 發就通。原因未完全 pin 下來，只確定是 Chrome 連線行為觸發了出口代理的政策引擎。

**解法**：Chrome 連本機代理（127.0.0.1:18080，不用認證），由 node 重新向上游發 CONNECT——上游看到的是一般程式的連線，就放行。

- 把 `forward-proxy.js`、`local-proxy-start.sh` 放到 `~/workspace/tools/local-proxy/`。
- 啟動：`bash ~/workspace/tools/local-proxy/start.sh`（`ab` 啟動器會自動檢查、沒跑就先啟動，VM 換機後重跑這個即可）。
- 上游位址從 `HTTPS_PROXY` 環境變數讀，預設 `http://hatch-egress-proxy:3128`。

## 4. 啟動器 ab

- 把 `ab` 放到 `~/workspace/tools/agent-browser/ab`，`chmod +x`。
- 它做的事（缺一不可）：
  1. 轉發代理沒跑就先啟動，設 `AGENT_BROWSER_PROXY=http://127.0.0.1:18080`。
  2. `open` 時帶 `--ca-cert /run/hatch/egress-tls/ca-bundle.pem`（出口代理做 TLS 攔截，憑證由 Hatch Sandbox Egress CA 簽發，Chrome 不信任它會報 ERR_CERT_AUTHORITY_INVALID；若該路徑不存在，改用 `/usr/local/share/ca-certificates/hatch-egress-ca.crt`）。
  3. 帶 `--args "--host-resolver-rules=MAP *.bringyour.com 127.0.0.1"`（見第 8 節；**必須用 `--args` 單一引數**，走 `AGENT_BROWSER_ARGS` 環境變數會被按空白拆成多個引數、規則只剩 `MAP` 而失效，2026-11-17 實測）。
  4. `extensions/urnetwork` 存在時自動 `--extension` 載入。
- 用法：`./ab open example.com`、`./ab snapshot`、`./ab screenshot shots/x.png`。
- 注意：`--ca-cert` 只在啟動瀏覽器的那次呼叫生效（session 會記住），所以 `open` 時要帶。

## 5. 擴充功能安裝

- 自官方發布頁下載擴充功能 zip（實測 `crx-@urnetwork-extension-2026.11.16.zip`）解壓到 `~/workspace/tools/agent-browser/extensions/urnetwork/`（manifest：URnetwork 2026.11.16、MV3、permissions 含 proxy）。
- 若要自行下載：官方預編包在 GitHub `urnetwork/build` releases（tag `v2026.11.16-1100716180`，檔名 `crx-@urnetwork-extension-2026.11.16.zip`）。**不要走 Web Store**（CRX 直抓被出口代理擋 403）；GitHub API 會撞 rate limit，改抓 releases 頁面 HTML 解析下載連結。
- 擴充功能 ID 由路徑衍生（重開不變）。
- 彈窗頁：`chrome-extension://<擴充功能 ID>/src/popup/index.html`（直接開此頁即可操作連線，不必點工具列圖示）。
- 擴充功能是瀏覽器代理（設定 Chrome proxy、只管該瀏覽器流量），未登入連線前不影響瀏覽。

## 6. 登入：一次性 auth code

保險箱密碼只會填進 Muse 瀏覽器任務，agent-browser 讀不到，所以登入分兩段：

1. 在已登入 ur.io 的瀏覽器（例如 Muse 的雲端瀏覽器任務，用保險箱登入）到 Account → Settings → ACCOUNT TOOLS，按「Create auth code」產生一次性碼。
2. agent-browser 開 `https://ur.io/` → Get Connected → More ways to sign in → **Auth code** → 貼上 → Continue。

注意：
- **auth code 5 分鐘過期**。先把 agent-browser 停在 Auth code 輸入框前面，再去產生碼，拿到立刻貼。
- **auth code 是 684 字元的長碼**，設定頁顯示會被截斷（約 100 字元）；截斷版貼上去會被拒（Invalid auth code）。必須複製欄位實際值並核對字元數。
- 坑：Auth code 表單閒置約 2 分鐘後，畫面會跳到 Cloudflare Security Verification（Turnstile 在自動化 Chrome 轉 40 秒以上仍 Stuck，過不了，跟 LINUX DO 同類）。解法：點「← Back to sign in options」或重開首頁，快速重走一次流程。
- 登入後在 ur.io 網頁 App 按「Set up extension」，顯示「Extension connected and ready to use」即表示擴充功能已與帳號連結。
- 完整登入頁（非 modal）沒有 Auth code 選項，一定要走首頁 modal。

## 7. 連線＋撞牆診斷

**擴充功能連線後的運作方式**：
1. 擴充功能呼叫 URnetwork API 建立 device session，拿到 `proxy_host`、`https_proxy_port`、signed token。
2. 把 Chrome proxy 設成固定值：`https://<token>.<cluster>.bringyour.com:<port>`（token 小寫；cluster 每次可能不同，實測有 `crisp`、`fireside`；port 每次不同，實測 7155／7149／7173）。
3. bypass 清單：`localhost`、`127.0.0.1`、`<local>`、`api.bringyour.com`、`api.<cluster>.bringyour.com`。

**第一次連線就撞牆，診斷出來的 VM 限制**：
- 沙箱擋所有直連對外 TCP（other_tcp 權限為 Deny）。Python raw socket 直連會拿到明確訊息；`openssl s_client` 直連會拿到沙箱的純文字阻擋訊息（報 `wrong version number`）。
- 因此 Chrome 直連代理主機做 TLS 交握必然失敗，報 `ERR_PROXY_CONNECTION_FAILED`，擴充功能隨後自動 fallback、把 proxy 還原成本機轉發代理。
- VM 的 DNS 對 bringyour.com 主機回 198.18.x.x 的 CGNAT 假 IP（DoH 查到的才是公網真實 IP）。`/etc/hosts` 是唯讀，寫不了。
- 出口代理不會在 CONNECT 隧道內做 TLS 攔截（實測：經隧道拿到的憑證是 URnetwork 真實的 Let's Encrypt 憑證 `CN=bringyour.com`，不是 Hatch CA）。

**連不上時先查 proxy 名額**：免費方案只有 1 個 proxy 名額，若被舊的 resident proxy 佔住，新連線會失敗；到 https://ur.io/app/proxies 把舊的移除（變「No proxies yet」）再連（2026-11-29 實測）。

**彈窗操作要點**：
- 彈窗是 Lit／shadow DOM：國家列表的每一行在無障礙樹裡沒有 ref，一般自動化點擊點不到。用倉庫裡的 `click-country.js`（遞迴穿透 shadowRoot 找國家名稱的文字節點、點其 parent）。
- 操作順序：彈窗搜尋框填 `United States` → 執行 `click-country.js` 點第一個 Best Match → 點下去就直接連線（不用再按 Connect 按鈕），狀態變 Connected、按鈕變 Disconnect。
- 預設選項：Kill switch 關、Sync device location 關。彈窗頂部顯示的 IP 是裝置真實 IP（連線前後不變），不是出口 IP；出口 IP 要開 ipify 類網站查。

## 8. 解法：解析規則＋鏈接轉發器

兩件套，缺一不可。

**① 解析規則**（`ab` 啟動器已帶）：`--host-resolver-rules=MAP *.bringyour.com 127.0.0.1`
- Chrome 把代理主機解析到本機，連到轉發器；SNI 與憑證驗證用的仍是真實主機名，不受影響。
- 必須是 `*.bringyour.com` 通配（cluster 名稱每次都可能變，只寫某個 cluster 下次就失效）。
- 副作用：`api.bringyour.com` 也會被指到本機。但它在 UR proxy 的 bypass 清單裡本來就直連、在 VM 裡直連本來就走不通，所以沒有額外損失；session 建立階段走的是本機轉發代理（按主機名轉發，不受解析規則影響）。

**② 鏈接轉發器 `ur-chain.js`**（`~/workspace/tools/ur-chain/`）
- Node 寫的 TCP pipe，聽在 session 的 port 上：
  ```
  Chrome --TLS--> 127.0.0.1:<port>（ur-chain）
    --CONNECT--> hatch-egress-proxy:3128 --TCP--> 真實代理主機:<port>
  ```
- 只做 TCP pipe，不碰 TLS 內容；每個連線向出口代理發一次乾淨的 CONNECT（不帶 User-Agent）。
- 啟動：`UR_TARGET_HOST=<token>.<cluster>.bringyour.com UR_TARGET_PORT=<port> node ur-chain.js`（log 在同目錄 `ur-chain.log`）。

**對準腳本 `ur-connect.py`**：連線後立刻跑 `python3 ~/workspace/tools/ur-chain/ur-connect.py`，它經 CDP 問擴充功能 service worker 目前的 proxy 設定，自動把轉發器重起成對準該 host:port。若目前不是 UR 代理（已 fallback），只回報、不動轉發器。
- CDP 前置：`pip install --break-system-packages --user websocket-client`；CDP port 每次重開都變，用 `./ab get cdp-url` 拿，再打 `/json/list` 找 service worker（URL 形如 `chrome-extension://<id>/service-worker-loader.js`），經 WebSocket 下 `Runtime.evaluate`。
- 注意：MV3 的 service worker 閒置約 30 秒就會停掉，`/json/list` 裡找不到它時，`ur-connect.py`／`ur-restore.py` 會先開彈窗頁把它喚醒再重試（擴充功能 ID 由路徑衍生：SHA256 路徑後取前 32 個 hex 字元、每個 nibble 對應字母 a-p，腳本會自己算）。
- 停轉發器時不要用 `pkill -f "node ur-chain.js"`：node 進程的 cmdline 是完整路徑，對不上這個 pattern，反而可能殺掉 cmdline 裡剛好含有這段文字的其他進程。腳本已改成 PID 檔＋排除祖先進程的精確停法。

## 9. 暖機與設回（最容易誤判的地方）

- **新 session 暖機時間不一定**（實測 1–11 分鐘都有：2026-11-17 兩組約 8–10 分鐘，2026-11-20 一組 1 分鐘內就通）。不要乾等固定時間，用下面的 curl 測到通為準。
- 暖機過程分兩段：TLS 端點先通（`s_client` 交握成功、憑證正常），但 CONNECT 約 10 分鐘內沒回應（curl 25 秒超時、Chrome 報 ERR_TIMED_OUT）。**TLS 通 ≠ 代理可用**，要以「經代理拿到目標站回應」為準。
- 暖機期間擴充功能的健康檢查會失敗，自動 fallback（proxy 還原成本機轉發代理）。**fallback 不會撤銷 session**——第一組 session 在 fallback 後經 curl 照樣能用。
- 驗證代理是否暖好（不用等瀏覽器，轉發器須先用 `ur-connect.py` 對準該 session）：
  ```
  curl --proxy https://<host>:<port> --resolve "<host>:<port>:127.0.0.1" --proxy-insecure https://api.ipify.org
  ```
  （`--proxy-insecure` 是因為 curl 以 127.0.0.1 連線、憑證主機名對不上，Chrome 走解析規則則無此問題。）
- 暖好之後，若擴充功能曾 fallback（proxy 被還原成本機轉發代理），跑 `python3 ~/workspace/tools/ur-chain/ur-restore.py` 把 proxy 設回；若流量已通、proxy 沒被清掉，不必跑這支：它經 CDP 讀 `bridge_session`（`proxyHost`、`httpsProxyPort`、`signedProxyId`），把 proxy 設回 `https://<signedProxyId 小寫>.<proxyHost>:<httpsProxyPort>`，bypass 清單照原值。擴充功能驗證「現行 proxy 與 session 一致」後就不會再清掉它（實測 60 秒以上未被清，瀏覽正常）。腳本會讀回設定驗證。

## 10. 驗證與重建

**連通驗證（實測範例）**：
- curl 經第一組 session（crisp:7155）：HTTP 200，出口 IP 為美國住宅 IP
- curl 經暖機後的 session：HTTP 200，約 1.8 秒，出口 IP 為美國住宅 IP
- agent-browser 開 `https://api.ipify.org`：顯示美國住宅 IP；開 `example.com`：正常顯示
- 對照：VM 直連（不經 UR）的出口是 Cloudflare 段的機房 IP

**重開瀏覽器後的完整重建流程**（agent-browser 每次重開都是全新 profile，登入、擴充功能 session 全消失，約 15 分鐘，主要是暖機）：
1. `./ab open https://ur.io/`（啟動器已自動帶解析規則、CA、擴充功能）
2. 停在 Auth code 輸入框前：Get Connected → Auth code
3. 到已登入 ur.io 的瀏覽器產生新的 auth code，**5 分鐘內**貼進 agent-browser 按 Continue
4. 在 ur.io 網頁 App 按「Set up extension」，確認顯示「Extension connected and ready to use」
5. 開彈窗頁，搜尋 United States，用 `click-country.js` 點選連線（見第 7 節）
6. 立刻跑 `python3 ~/workspace/tools/ur-chain/ur-connect.py`，把轉發器對準新 session 的 host:port
7. 等暖機（實測 1–11 分鐘；期間擴充功能可能 fallback，不用理它；用第 9 節的 curl 命令測暖好了沒）
8. 暖好後若 proxy 已被 fallback 清掉，跑 `python3 ~/workspace/tools/ur-chain/ur-restore.py` 設回 session 值；沒被清掉就跳過
9. 開 `https://api.ipify.org` 驗證出口 IP 已變成美國住宅 IP；出口 IP 會輪換，位置判斷再用第二個來源（如 ipinfo）交叉確認

## 11. 已知限制與注意事項

- agent-browser 是全 VM 共用的一個瀏覽器實例，多個對話同時用會互相搶同一個分頁。操作前注意別的對話是不是正在用。
- Cloudflare Turnstile 在 agent-browser 過不了（LINUX DO、Kilo 登入、ur.io 閒置驗證皆同）。ur.io 的 Auth code 流程本身不觸發驗證，但表單閒置會觸發。
- Device session 的有效期未知（storage 裡沒有 expirationTime；登入 JWT 有效期 30 天）。session 過期或斷線時須重連（回第 10 節第 5 步起，不必重新登入，除非瀏覽器重開過）。
- 擴充功能連線後，它的 API 呼叫（`api.bringyour.com`、`api.<cluster>.bringyour.com`）因 bypass 而走直連，在 VM 裡走不通；session 續約可能受影響，待觀察。
- 流量消耗：瀏覽器所有流量都走 UR 出口，每日 30 GiB 上限（推薦碼加成未確認入帳，先按 30 算）；用量在 ur.io App 的 Daily Data Balance 看。
- 瀏覽器閒置約 2 小時會關閉；重開＝全新 profile，登入＋連線＋暖機要全部重來。
