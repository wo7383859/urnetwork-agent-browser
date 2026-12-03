// ur-chain.js — 讓 agent-browser 的 Chrome 連上 URnetwork 代理。
//
// 背景（2026-11-17 實測）：URnetwork 擴充功能連線後會把 Chrome 的 proxy
// 設成 https://<token>.<cluster>.bringyour.com:<port>（cluster 每次可能不同，
// 實測有 crisp、fireside），Chrome 須直連該主機做 TLS 交握。但 VM 沙箱擋
// 所有直連對外 TCP（other_tcp 權限為 Deny）：直連的 TLS 交握拿到沙箱的
// 純文字阻擋訊息，Chrome 報 ERR_PROXY_CONNECTION_FAILED，擴充功能隨後
// 自動 fallback、把 proxy 還原成本機轉發代理。
//
// 解法：本機 TCP 鏈接轉發。Chrome 以為連的是 UR 代理主機（Chrome 啟動時
// 帶 --host-resolver-rules=MAP *.bringyour.com 127.0.0.1，把該主機指到
// 本機，轉發器聽在同 port），實際流量是：
//   Chrome --TLS--> 127.0.0.1:7155（本轉發器）
//     --CONNECT--> hatch-egress-proxy:3128 --TCP--> 真實 UR 代理主機:7155
// 轉發器只做 TCP pipe，不碰 TLS 內容，所以 SNI／憑證驗證都不受影響，
// 擴充功能的 proxy 設定也不用改。
//
// 用法：
//   UR_TARGET_HOST=<token>.crisp.bringyour.com UR_TARGET_PORT=7155 node ur-chain.js
// （session 換了 token 就換了主機，須重跑；見同目錄 ur-connect.py）

const net = require('net');

const TARGET_HOST = process.env.UR_TARGET_HOST;
const TARGET_PORT = Number(process.env.UR_TARGET_PORT);
const LISTEN_PORT = Number(process.env.UR_LISTEN_PORT || TARGET_PORT);

if (!TARGET_HOST || !TARGET_PORT) {
  console.error('Usage: UR_TARGET_HOST=<host> UR_TARGET_PORT=<port> node ur-chain.js');
  process.exit(1);
}

const UPSTREAM = new URL(
  process.env.HTTPS_PROXY ||
    process.env.https_proxy ||
    'http://hatch-egress-proxy:3128'
);
const UP_HOST = UPSTREAM.hostname;
const UP_PORT = Number(UPSTREAM.port || 3128);

function log(...args) {
  console.log(new Date().toISOString(), ...args);
}

const server = net.createServer((client) => {
  const buffered = [];
  let upstream = null;
  let ready = false;
  let dead = false;

  const cleanup = () => {
    if (dead) return;
    dead = true;
    try { client.destroy(); } catch (_) {}
    try { if (upstream) upstream.destroy(); } catch (_) {}
  };

  client.on('data', (chunk) => {
    if (dead) return;
    if (!ready) buffered.push(chunk);
    else upstream.write(chunk);
  });
  client.on('error', cleanup);
  client.on('close', cleanup);

  upstream = net.createConnection(UP_PORT, UP_HOST, () => {
    upstream.write(
      `CONNECT ${TARGET_HOST}:${TARGET_PORT} HTTP/1.1\r\n` +
      `Host: ${TARGET_HOST}:${TARGET_PORT}\r\n` +
      `Proxy-Connection: keep-alive\r\n\r\n`
    );
    let buf = Buffer.alloc(0);
    const onData = (d) => {
      buf = Buffer.concat([buf, d]);
      const idx = buf.indexOf('\r\n\r\n');
      if (idx === -1) return;
      const header = buf.subarray(0, idx).toString('latin1');
      const ok = /^HTTP\/1\.[01] 200/.test(header);
      log('CONNECT', `${TARGET_HOST}:${TARGET_PORT}`, '->', header.split('\r\n')[0]);
      if (!ok || dead) {
        try { client.write(buf); } catch (_) {}
        cleanup();
        return;
      }
      const rest = buf.subarray(idx + 4);
      upstream.off('data', onData);
      ready = true;
      for (const b of buffered) upstream.write(b);
      buffered.length = 0;
      if (rest.length) client.write(rest);
      upstream.pipe(client);
    };
    upstream.on('data', onData);
  });
  upstream.on('error', (e) => {
    log('upstream error', e.message);
    cleanup();
  });
});

server.listen(LISTEN_PORT, '127.0.0.1', () => {
  log(`ur-chain listening 127.0.0.1:${LISTEN_PORT} -> ${TARGET_HOST}:${TARGET_PORT} via ${UP_HOST}:${UP_PORT}`);
});
server.on('error', (e) => {
  log('listen error', e.message);
  process.exit(1);
});
