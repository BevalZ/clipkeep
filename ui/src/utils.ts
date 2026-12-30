export interface HighlightSegment {
  text: string;
  hit: boolean;
}

const MAX_HIGHLIGHT_HITS = 20;

// Mirror the positive terms accepted by db::search_terms. Only visible previews need matches.
export function highlightPattern(keyword: string): RegExp | null {
  const terms: string[] = [];
  let count = 0;
  for (const match of keyword.matchAll(/(-(?=\S))?=?(?:"([^"]+)"(?=\s|$)|(\S+))/g)) {
    const word = match[2] ?? match[3];
    if (!match[1] && word.length <= 800) terms.push(word);
    if (++count === 32) break;
  }
  if (!terms.length) return null;
  const pattern = terms.sort((a, b) => b.length - a.length)
    .map((term) => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  return new RegExp(pattern.join("|"), "gi");
}

export function splitHighlight(text: string, pattern: RegExp): HighlightSegment[] {
  const out: HighlightSegment[] = [];
  let cursor = 0;
  let hits = 0;
  for (const match of text.matchAll(pattern)) {
    const idx = match.index;
    if (idx > cursor) out.push({ text: text.slice(cursor, idx), hit: false });
    out.push({ text: match[0], hit: true });
    cursor = idx + match[0].length;
    if (++hits === MAX_HIGHLIGHT_HITS) break;
  }
  if (cursor < text.length) out.push({ text: text.slice(cursor), hit: false });
  return out;
}

// Leave punctuation between two links and closing Chinese punctuation out.
const webTail = /(?:(?![,;](?:https?:\/\/|www\.|[\u3400-\u9fff]))[^\s<>"'`，。；！？、）》」』】|])+/i;
// Keep scheme-less hosts copyable in the picker without making them openable URLs.
const host = /\b(?:[a-z\d-]{1,63}\.){1,5}(?:com|cn|org|net|edu|gov|io|dev|app|co|me|top)\b/i;
export const WEB_ADDRESS = new RegExp([
  /\b(?:https?:\/\/|www\.)/.source + webTail.source,
  host.source + "(?:[:/?#]" + webTail.source + ")?",
].join("|"), "i");
const URL_RE = new RegExp(/\bhttps?:\/\//.source + webTail.source, "i");
const closing = new Map([[")", "("], ["]", "["], ["}", "{"]]);

/** Strip prose punctuation, retaining balanced brackets in URLs and paths. */
export function trimWebAddress(value: string) {
  let end = value.length;
  const surplus = new Map<string, number>();
  while (end) {
    const ch = value[end - 1];
    if (/[.,;:!?：]/.test(ch)) {
      end--;
      continue;
    }
    const open = closing.get(ch);
    if (!open) break;
    // Count only once per bracket type even for very long punctuation tails.
    if (!surplus.has(ch)) {
      let count = 0;
      for (const c of value) count += Number(c === ch) - Number(c === open);
      surplus.set(ch, count);
    }
    const count = surplus.get(ch)!;
    if (count <= 0) break;
    surplus.set(ch, count - 1);
    end--;
  }
  return value.slice(0, end);
}

/** Extracts the first safe http(s) URL from a clip text, trimming trailing sentence punctuation. */
export function extractHttpUrl(text: string): string | null {
  const match = URL_RE.exec(text);
  if (!match) return null;
  const url = trimWebAddress(match[0]);
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (!parsed.hostname) return null;
    return url;
  } catch {
    return null;
  }
}

const MAX_JSON_FORMAT_CHARS = 512 * 1024;

/** Parses strict JSON objects/arrays (`{...}` or `[...]`), returning null for scalars or invalid JSON. */
export function tryParseJsonContainer(text: string): unknown | null {
  if (text.length > MAX_JSON_FORMAT_CHARS) return null;
  const trimmed = text.trim();
  if (trimmed.length < 2) return null;
  const isContainer =
    (trimmed.startsWith("{") && trimmed.endsWith("}")) ||
    (trimmed.startsWith("[") && trimmed.endsWith("]"));
  if (!isContainer) return null;
  try {
    return JSON.parse(trimmed) as unknown;
  } catch {
    return null;
  }
}

export interface ColorVariants {
  hex: string;
  rgb: string;
  hsl: string;
}

/** Converts a 3/4/6/8-digit hex color string into HEX, RGB(A), and HSL(A) copyable strings. */
export function formatColorVariants(hexInput: string): ColorVariants | null {
  const clean = hexInput.trim();
  if (!clean.startsWith("#")) return null;
  const digits = clean.slice(1);
  if (!/^[0-9a-fA-F]+$/.test(digits)) return null;

  let r: number;
  let g: number;
  let b: number;
  let a: number | null = null;
  if (digits.length === 3 || digits.length === 4) {
    r = parseInt(digits[0] + digits[0], 16);
    g = parseInt(digits[1] + digits[1], 16);
    b = parseInt(digits[2] + digits[2], 16);
    if (digits.length === 4) a = parseInt(digits[3] + digits[3], 16) / 255;
  } else if (digits.length === 6 || digits.length === 8) {
    r = parseInt(digits.slice(0, 2), 16);
    g = parseInt(digits.slice(2, 4), 16);
    b = parseInt(digits.slice(4, 6), 16);
    if (digits.length === 8) a = parseInt(digits.slice(6, 8), 16) / 255;
  } else {
    return null;
  }

  const rn = r / 255;
  const gn = g / 255;
  const bn = b / 255;
  const max = Math.max(rn, gn, bn);
  const min = Math.min(rn, gn, bn);
  const delta = max - min;
  const l = (max + min) / 2;
  let h = 0;
  let s = 0;
  if (delta !== 0) {
    s = delta / (1 - Math.abs(2 * l - 1));
    if (max === rn) h = ((gn - bn) / delta) % 6;
    else if (max === gn) h = (bn - rn) / delta + 2;
    else h = (rn - gn) / delta + 4;
    h = Math.round(h * 60);
    if (h < 0) h += 360;
  }
  const sPct = Math.round(s * 100);
  const lPct = Math.round(l * 100);

  if (a !== null && a < 1) {
    const alpha = Number(a.toFixed(2));
    return {
      hex: clean.toLowerCase(),
      rgb: `rgba(${r}, ${g}, ${b}, ${alpha})`,
      hsl: `hsla(${h}, ${sPct}%, ${lPct}%, ${alpha})`,
    };
  }
  return {
    hex: clean.toLowerCase(),
    rgb: `rgb(${r}, ${g}, ${b})`,
    hsl: `hsl(${h}, ${sPct}%, ${lPct}%)`,
  };
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}
