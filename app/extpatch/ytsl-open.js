// Oshi Deck: WebView2 has no chrome.windows API, so LiveTL's background asks the page
// to open its popups with window.open instead (the app turns those into app windows).
chrome.runtime.onMessage.addListener((m) => { if (m && m.type === 'ytsl-open' && m.url) window.open(m.url, '_blank'); });
