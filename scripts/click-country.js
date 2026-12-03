// click-country.js — 在 URnetwork 擴充功能彈窗頁點選國家。
//
// 背景：彈窗是 Lit 元件（shadow DOM），國家列表的每一行在無障礙樹裡
// 沒有 ref，一般的自動化點擊點不到。須用這段程式碼遞迴穿透 shadowRoot，
// 找到國家名稱的文字節點，點它的 parent。
//
// 用法：
//   1. 在 agent-browser 開彈窗頁：
//      chrome-extension://<擴充功能 ID>/src/popup/index.html
//   2. 在搜尋框輸入 United States（用 agent-browser 的 fill 功能或手動輸入），
//      等列表篩出 Best Match。
//   3. 用 agent-browser 的 eval 功能執行這段程式碼（或貼到該頁的
//      DevTools Console 執行）。
// 點下去就直接連線（不用再按 Connect 按鈕），狀態變 Connected、按鈕變 Disconnect。
//
// 換國家：把下面 COUNTRY 改成彈窗裡顯示的國家名稱即可。

(function () {
  const COUNTRY = 'United States';

  function findText(node) {
    if (node.nodeType === Node.TEXT_NODE && node.textContent.trim() === COUNTRY) {
      return node;
    }
    for (const child of node.childNodes || []) {
      const hit = findText(child);
      if (hit) return hit;
    }
    if (node.shadowRoot) {
      const hit = findText(node.shadowRoot);
      if (hit) return hit;
    }
    return null;
  }

  const textNode = findText(document);
  if (!textNode) return 'not found: ' + COUNTRY;
  const clickable = textNode.parentElement;
  if (!clickable) return 'no parent element';
  clickable.click();
  return 'clicked: ' + COUNTRY;
})()
