// Scan one line at a time so repeated lines never fill an intermediate array.
function uniqueLines(text: string) {
  const seen = new Set<string>();
  for (const match of text.matchAll(/([^\r\n]*)(?:\r\n?|\n|$)/g)) {
    if (match[0]) seen.add(match[1]);
  }
  const newline = text.includes("\r\n") ? "\r\n" : "\n";
  return Array.from(seen).join(newline) + (/[\r\n]$/.test(text) ? newline : "");
}

export const textActions = {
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
