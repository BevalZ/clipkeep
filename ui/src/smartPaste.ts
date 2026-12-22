// Scan one line at a time so repeated lines never fill an intermediate array.
function uniqueLines(text: string) {
  const seen = new Set<string>();
  for (const match of text.matchAll(/([^\r\n]*)(?:\r\n?|\n|$)/g)) {
    if (match[0]) seen.add(match[1]);
  }
  const newline = text.includes("\r\n") ? "\r\n" : "\n";
  return Array.from(seen).join(newline) + (/[\r\n]$/.test(text) ? newline : "");
}

// Keep the original encoding, repeated business parameters, fragments and surrounding text.
function stripTracking(text: string) {
  return text.replace(/\bhttps?:\/\/[^\s<>"'`，。；！？、）》」』】]+/gi, (match) => {
    const query = match.indexOf("?");
    const hash = match.indexOf("#");
    if (query < 0 || (hash >= 0 && hash < query)) return match;
    let end = hash < 0 ? match.length : hash;
    while (hash < 0 && end > query + 1 && ".,;:!?：)]}".includes(match[end - 1])) end--;
    const params = match.slice(query + 1, end).split("&");
    const kept = params.filter((part) => !/^(?:utm_[\w-]+|gclid|fbclid|msclkid|dclid|ttclid|mc_cid|mc_eid)(?:=|$)/i.test(part));
    if (kept.length === params.length) return match;
    return match.slice(0, query) + (kept.length ? "?" + kept.join("&") : "") + match.slice(end);
  });
}

export const textActions = {
  清除链接追踪参数: stripTracking,
  去首尾空白: (s: string) => s.trim(),
  合为一行: (s: string) => s.trim().replace(/\s+/g, (space) => /[\r\n]/.test(space) ? " " : space),
  去全部空白: (s: string) => s.replace(/\s+/g, ""),
  去空行: (s: string) => s.replace(/[^\r\n]*(?:\r\n?|\n|$)/g, (line) => line.trim() ? line : ""),
  去重复行: uniqueLines,
  转大写: (s: string) => s.toUpperCase(),
  转小写: (s: string) => s.toLowerCase(),
  仅保留数字: (s: string) => s.replace(/[^0-9０-９]/g, ""),
  去外层引号: (s: string) => {
    const text = s.trim();
    const pair = text[0] + text[text.length - 1];
    return text.length > 1 && ['""', "''", "“”", "‘’", "「」", "『』"].includes(pair) ? text.slice(1, -1) : s;
  },
  "URL 编码": encodeURIComponent,
  "URL 解码": decodeURIComponent,
};
