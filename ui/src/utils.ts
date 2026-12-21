export interface HighlightSegment {
  text: string;
  hit: boolean;
}

const MAX_HIGHLIGHT_HITS = 20;

/**
 * Splits `text` into plain/highlighted segments for case-insensitive keyword matching.
 * Rendered as Vue text nodes (never v-html) so untrusted clipboard text cannot inject HTML.
 */
export function splitHighlight(text: string, keyword: string): HighlightSegment[] {
  const needle = keyword.trim();
  if (!needle || !text) return [{ text, hit: false }];

  const lowerText = text.toLocaleLowerCase();
  const lowerNeedle = needle.toLocaleLowerCase();
  if (lowerText.length !== text.length || lowerNeedle.length !== needle.length) {
    // Fallback when locale lowercasing shifts UTF-16 indices (e.g. Turkish İ).
    const idx = text.indexOf(needle);
    if (idx === -1) return [{ text, hit: false }];
    const out: HighlightSegment[] = [];
    if (idx > 0) out.push({ text: text.slice(0, idx), hit: false });
    out.push({ text: text.slice(idx, idx + needle.length), hit: true });
    if (idx + needle.length < text.length) out.push({ text: text.slice(idx + needle.length), hit: false });
    return out;
  }

  const out: HighlightSegment[] = [];
  let cursor = 0;
  let hits = 0;
  while (hits < MAX_HIGHLIGHT_HITS) {
    const idx = lowerText.indexOf(lowerNeedle, cursor);
    if (idx === -1) break;
    if (idx > cursor) out.push({ text: text.slice(cursor, idx), hit: false });
    out.push({ text: text.slice(idx, idx + needle.length), hit: true });
    cursor = idx + needle.length;
    hits += 1;
  }
  if (!out.length) return [{ text, hit: false }];
  if (cursor < text.length) out.push({ text: text.slice(cursor), hit: false });
  return out;
}

const URL_RE = /\bhttps?:\/\/[^\s<>"'`]+/i;
const TRAILING_PUNCT_RE = /[.,;:!?，。；：！？、》」』】]+$/;

/** Extracts the first safe http(s) URL from a clip text, trimming trailing sentence punctuation. */
export function extractHttpUrl(text: string): string | null {
  const match = URL_RE.exec(text);
  if (!match) return null;
  let url = match[0].replace(TRAILING_PUNCT_RE, "");
  // Balance trailing closing brackets/parens commonly wrapped around URLs in prose/markdown.
  while (url.length > 8) {
    const last = url[url.length - 1];
    if (last === ")" && countChar(url, "(") < countChar(url, ")")) {
      url = url.slice(0, -1);
    } else if (last === "]" && countChar(url, "[") < countChar(url, "]")) {
      url = url.slice(0, -1);
    } else if (last === "}" && countChar(url, "{") < countChar(url, "}")) {
      url = url.slice(0, -1);
    } else {
      break;
    }
  }
  url = url.replace(TRAILING_PUNCT_RE, "");
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (!parsed.hostname) return null;
    return url;
  } catch {
    return null;
  }
}

function countChar(s: string, ch: string): number {
  let n = 0;
  for (let i = 0; i < s.length; i += 1) {
    if (s[i] === ch) n += 1;
  }
  return n;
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
