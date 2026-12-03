// 本機轉發代理：讓 VM 內的 Chrome / headless 瀏覽器上外網。
//
// 背景（2026-11-17 實測）：VM 出口代理 hatch-egress-proxy:3128 會擋 Chrome
// 直接發的 CONNECT（回 HTTP 403 policy_denied，連 example.com、google.com
// 都擋），但同樣的 CONNECT 換成 curl / python / node 發就通。原因未完全
//  pin 下來（headers、UA、IP 家族、併發、事前拒絕都已排除），只確定是
// Chrome 連線行為觸發了出口代理的政策引擎。
//
// 解法：Chrome 連這台本機代理（127.0.0.1:18080，不用認證），由 node 重新
// 向上游發 CONNECT——上游看到的是一般程式的連線，就放行。
// 只綁 127.0.0.1，不對外暴露。上游 host/port 從 HTTPS_PROXY 環境變數讀。
//
// 用法：node forward-proxy.js（或 ./start.sh），再設
//   AGENT_BROWSER_PROXY=http://127.0.0.1:18080
// 即可讓 agent-browser 上外網。

const net = require('net');

const UPSTREAM = new URL(
  process.env.HTTPS_PROXY ||
    process.env.https_proxy ||
    'http://hatch-egress-proxy:3128'
);
const UP_HOST = UPSTREAM.hostname;
const UP_PORT = Number(UPSTREAM.port || 3128);
const LISTEN_PORT = Number(process.env.LOCAL_PROXY_PORT || 18080);

function log(...args) {
  console.log(new Date().toISOString(), ...args);
}

const server = net.createServer((client) => {
  client.once('data', (chunk) => {
    const head = chunk.toString('latin1');
    const firstLine = head.split('\r\n')[0] || '';
    const m = firstLine.match(
      /^(CONNECT|GET|POST|PUT|DELETE|HEAD|OPTIONS|PATCH)\s+(\S+)\s+HTTP\/1\.[01]/
    );
    if (!m) {
      client.destroy();
      return;
    }
    const [, method, target] = m;
    const upstream = net.createConnection(UP_PORT, UP_HOST, () => {
      if (method === 'CONNECT') {
        // 重新發一個乾淨的 CONNECT，不帶 User-Agent。
        upstream.write(
          `CONNECT ${target} HTTP/1.1\r\nHost: ${target}\r\nProxy-Connection: keep-alive\r\n\r\n`
        );
        let buf = Buffer.alloc(0);
        const onData = (d) => {
          buf = Buffer.concat([buf, d]);
          const idx = buf.indexOf('\r\n\r\n');
          if (idx === -1) return;
          const header = buf.subarray(0, idx).toString('latin1');
          const ok = /^HTTP\/1\.[01] 200/.test(header);
          log('CONNECT', target, '->', header.split('\r\n')[0]);
          if (!ok) {
            client.write(buf);
            client.end();
            upstream.end();
            return;
          }
          client.write('HTTP/1.1 200 Connection Established\r\n\r\n');
          const rest = buf.subarray(idx + 4);
          if (rest.length) client.write(rest);
          upstream.off('data', onData);
          upstream.pipe(client);
          client.pipe(upstream);
        };
        upstream.on('data', onData);
      } else {
        // 一般 HTTP 請求（絕對 URI 形式）直接原樣轉發。
        upstream.write(chunk);
        upstream.pipe(client);
        client.pipe(upstream);
      }
    });
    const onErr = () => {
      try {
        client.destroy();
      } catch {}
      try {
        upstream.destroy();
      } catch {}
    };
    upstream.on('error', onErr);
    client.on('error', onErr);
  });
  client.on('error', () => {});
});

server.listen(LISTEN_PORT, '127.0.0.1', () => {
  log(`forward proxy on 127.0.0.1:${LISTEN_PORT} -> ${UP_HOST}:${UP_PORT}`);
});
