import { trimWebAddress, WEB_ADDRESS } from "./utils";

// Only inspect the text currently open in the preview. Values are exact slices
// of that text, including phone formatting, URL escapes and key padding.
export interface PreviewPart {
  label: string;
  value: string;
}

const fields: [string, RegExp][] = [
  ["网址", /网站地址|网址|网站|官网|网页链接|链接|网页地址|\b(?:url|website|link)\b/i],
  ["邮箱", /电子邮件|电子邮箱|邮箱|邮件地址|\be-?mail\b/i],
  ["手机", /(?:联系)?手机(?:号码?|电话)?|移动电话|\bmobile\b/i],
  ["电话", /(?:联系|固定|办公|收件人|收货人)?电话(?:号码?)?|联系方式|座机|固话|\b(?:phone|tel|telephone)\b/i],
  ["姓名", /收件人(?:姓名)?|收货人(?:姓名)?|联系人|姓名|\bname\b/i],
  ["地址", /(?:收货|收件|详细|具体|联系|邮寄|配送|送货|家庭|公司|所在)?地址|所在地区|发货至|寄送至|\baddress\b/i],
  ["密钥", /(?:API[ _-]?)?[密秘]钥|令牌|\b(?:(?:api|access|secret|private)[ _-]?)?(?:key|token|secret)\b/i],
  ["验证码", /验证码|校验码|取件码|提取码/],
];

// Consume complete links and mailboxes before looking for field names or
// numbers. In particular, "?phone=..." belongs to the URL, not a new field.
const field = fields.map(([, pattern]) => pattern.source).join("|");
const separators = [
  `(?<url>${WEB_ADDRESS.source})`,
  String.raw`(?<field>${field})["'”】]?(?:[ \t]*[:：=][ \t]*|[ \t]+|[是为][ \t]*|(?=[+＋（(0-9０-９]))`,
  String.raw`[\r\n\t，,;；|、。！？]+|-{4,}`,
];
const email = /\b[\w.+%-]{1,64}@[\w.-]{1,253}\.[a-z]{2,24}\b/i;
const tokens = new RegExp(separators.join("|"), "gi");
const withEmail = new RegExp([`(?<email>${email.source})`, ...separators].join("|"), "gi");
const mobile = /(?:(?:\+|\b)86[ -]?|\b)1[3-9]\d[ -]?\d{4}[ -]?\d{4}\b/;
const landline = /(?:[(（]0\d{2,3}[)）]|\b0\d{2,3})[ -]?\d{3,4}[ -]?\d{4}\b(?:[ -]?(?:转|分机|ext\.?|-)[ ]?\d{1,6}\b)?/;
const service = /\b[48]00[ -]?\d{3}[ -]?\d{4}\b/;
const phone = new RegExp(`(${mobile.source})|${landline.source}|${service.source}`, "gi");
const address = /[\u3400-\u9fff]{2}(?:省|市|县|区|镇|乡|村|街道|路|街|巷|弄|大道)/;
const key = /^(?:[\w.+/=-]{20,}|(?:[\da-z]{4,6}-){3,}[\da-z]{4,6})$/i;
const limit = 80;

function unquote(value: string) {
  const text = value.trim();
  return ['""', "''", "“”", "「」", "『』", "【】"].includes(text[0] + text[text.length - 1])
    ? text.slice(1, -1).trim() : text;
}

export function splitPreview(text: string) {
  const parts: PreviewPart[] = [];
  const seen = new Map<string, PreviewPart>();
  let limited = false;

  function add(label: string, value: string) {
    if (!value.trim() || value.includes("\0")) return;
    const existing = seen.get(value);
    if (existing) {
      if (existing.label === "片段" || label === "密钥") existing.label = label;
      return;
    }
    if (parts.length === limit) {
      limited = true;
      return;
    }
    const part = { label, value };
    seen.set(value, part);
    parts.push(part);
  }

  function fragment(raw: string, label: string) {
    let value = unquote(raw);
    if (label === "地址") value = value.replace(/,+$/, "");
    if (!value || /^[\s.。:：/()（）\[\]【】"'“”{}<>]+$/.test(value)) return;
    if (!label && /^(?:收件人|收货人|联系人|姓名)[\u3400-\u9fff]{2,5}$/.test(value)) {
      label = "姓名";
      value = value.replace(/^(?:收件人|收货人|联系人|姓名)/, "");
    }
    if (!label && address.test(value)) {
      label = "地址";
      value = value.replace(/^(?:收货|收件|详细|联系|邮寄)?地址/, "");
    }
    add(label || "片段", value);
  }

  function segment(raw: string, label: string) {
    if (!raw || (!label && seen.has(raw))) return;
    const value = unquote(raw);
    if (!value) return;
    if (!label && key.test(value) && /\d/.test(value) && /[a-z]/i.test(value)) label = "密钥";
    if (label === "密钥" || label === "验证码") {
      const item = value.split(/\s/, 1)[0];
      add(label, item);
      fragment(value.slice(item.length), "");
      return;
    }
    if (label === "网址" || label === "邮箱") {
      add(label, value);
      return;
    }
    // Normalize only for matching. These substitutions preserve UTF-16 offsets.
    const normalized = value.replace(/[０-９＋－]/g, d => String.fromCharCode(d.charCodeAt(0) - 0xfee0))
      .replace(/[　\u00a0]/g, " ");
    let start = 0;
    for (const match of normalized.matchAll(phone)) {
      fragment(value.slice(start, match.index), label);
      start = match.index + match[0].length;
      add(match[1] ? "手机" : "电话", value.slice(match.index, start));
      label = "";
      if (limited) return;
    }
    fragment(value.slice(start), label);
  }

  let start = 0;
  let label = "";
  for (const match of text.matchAll(text.includes("@") ? withEmail : tokens)) {
    // A labelled street address often contains city, state and ZIP commas.
    if (label === "地址" && match[0] === "," && /[a-z0-9]/i.test(text[start])) continue;
    segment(text.slice(start, match.index), label);
    if (limited) break;
    start = match.index + match[0].length;
    const { url, email, field } = match.groups!;
    label = "";
    if (field) label = fields.find(([, pattern]) => pattern.test(field))![0];
    else if (email) add("邮箱", email);
    else if (url) add("网址", trimWebAddress(url));
  }
  if (!limited) segment(text.slice(start), label);
  if (parts.length === 1 && parts[0].label === "片段" && parts[0].value === text.trim()) parts.pop();
  return { parts, limited };
}
