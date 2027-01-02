export type CommandIconName =
  | "image"
  | "file-text"
  | "pin"
  | "star"
  | "star-off"
  | "folder"
  | "palette"
  | "key"
  | "link"
  | "git"
  | "globe"
  | "terminal"
  | "braces"
  | "folder-open"
  | "mail"
  | "calendar"
  | "copy"
  | "trash";

export type CommandGroup = "content" | "date" | "type";

export interface SlashCommand {
  cmd: string;
  aliases: string[];
  label: string;
  description: string;
  example: string;
  icon: CommandIconName;
  group: CommandGroup;
  insertText?: string;
  template?: boolean;
}

export interface ActiveFilterToken {
  raw: string;
  canonical: string;
  label: string;
  icon: CommandIconName;
  start: number;
  end: number;
}

export interface PendingSlash {
  start: number;
  end: number;
  text: string;
  looksLikeDate: boolean;
}

export interface TokenSpan {
  start: number;
  end: number;
}

export interface SearchState {
  active: ActiveFilterToken[];
  pending: PendingSlash | null;
  keyword: string;
  escaped: boolean;
  clean: boolean;
  cleanToken: TokenSpan | null;
}

// A global action, never a composable search filter.
export const DEDUP_COMMAND: SlashCommand = {
  cmd: "/dedup",
  aliases: [],
  label: "一键清除重复",
  description: "一键清除重复 · 先预览全部历史",
  example: "/dedup",
  icon: "copy",
  group: "type",
};

const CLEAN_COMMAND: SlashCommand = {
  cmd: "/clean",
  aliases: ["clean"],
  label: "清理",
  description: "清理当前筛选的普通记录（保留收藏/置顶/分组）",
  example: "/img clean",
  icon: "trash",
  group: "type",
  insertText: "clean",
};

const currentYear = new Date().getFullYear();

export const SLASH_COMMANDS: SlashCommand[] = [
  {
    cmd: "/img",
    aliases: ["/image"],
    label: "图片",
    description: "按图片文件名、备注或已保存的图片文字查找",
    example: "/img 截图",
    icon: "image",
    group: "type",
  },
  {
    cmd: "/ocr",
    aliases: [],
    label: "图片文字",
    description: "只查找主动保存的图片文字",
    example: "/ocr 发票",
    icon: "file-text",
    group: "type",
  },
  {
    cmd: "/note",
    aliases: [],
    label: "备注",
    description: "仅搜索备注和标签",
    example: "/note #售后",
    icon: "file-text",
    group: "type",
  },
  {
    cmd: "/template", aliases: [], label: "文本模板", description: "粘贴时展开变量的记录",
    example: "/template 回复", icon: "braces", group: "type",
  },
  {
    cmd: "/app:chrome",
    insertText: "/app:",
    aliases: ["/app"],
    label: "来源应用",
    description: "按程序名筛选，如 /app:chrome",
    example: "/app:chrome /link",
    icon: "folder-open",
    group: "type",
    template: true,
  },
  {
    cmd: "/freq", aliases: [], label: "常用", description: "使用次数从多到少",
    example: "/freq /link", icon: "star", group: "type",
  },
  {
    cmd: "/old", aliases: [], label: "最早", description: "最早更新的记录在前",
    example: "/old", icon: "calendar", group: "type",
  },
  {
    cmd: "/large", aliases: [], label: "最大", description: "按大小从大到小排列",
    example: "/large /img", icon: "file-text", group: "type",
  },
  {
    cmd: "/size>1mb",
    aliases: ["/size"],
    label: "大小",
    description: "按大小筛选，可改为 <10kb 等",
    example: "/img /size>1mb clean",
    icon: "file-text",
    group: "type",
    template: true,
  },
  {
    cmd: "/key",
    aliases: ["/token", "/secret"],
    label: "密钥",
    description: "sk-、Token、私钥等凭据",
    example: "/key sk-",
    icon: "key",
    group: "content",
  },
  {
    cmd: "/link",
    aliases: ["/url"],
    label: "链接",
    description: "http/https、www 网址",
    example: "/link github",
    icon: "link",
    group: "content",
  },
  {
    cmd: "/git",
    aliases: [],
    label: "Git",
    description: "Git 命令、仓库地址、diff",
    example: "/git rebase",
    icon: "git",
    group: "content",
  },
  {
    cmd: "/today",
    aliases: ["/td"],
    label: "今天",
    description: "今天记录的条目",
    example: "/today 会议",
    icon: "calendar",
    group: "date",
  },
  {
    cmd: "/yesterday",
    aliases: ["/yestoday", "/yd"],
    label: "昨天",
    description: "昨天记录的条目",
    example: "/yesterday 报表",
    icon: "calendar",
    group: "date",
  },
  {
    cmd: "/7d",
    aliases: ["/week"],
    label: "近 7 天",
    description: "最近 7 天（支持 /Nd 如 /14d）",
    example: "/7d /link",
    icon: "calendar",
    group: "date",
  },
  {
    cmd: "/30d",
    aliases: ["/month"],
    label: "近 30 天",
    description: "最近 30 天记录",
    example: "/30d 发票",
    icon: "calendar",
    group: "date",
  },
  {
    cmd: `/${currentYear}-01to${currentYear}-12`,
    aliases: ["/date", "/range"],
    label: "日期区间",
    description: "按年/月/日或范围，可接关键词",
    example: `/${currentYear}-01to${currentYear}-12 发票`,
    icon: "calendar",
    group: "date",
    insertText: `/${currentYear}-`,
    template: true,
  },
  {
    cmd: "/cmd",
    aliases: ["/sh"],
    label: "命令",
    description: "docker、cargo、curl 等命令",
    example: "/cmd docker",
    icon: "terminal",
    group: "content",
  },
  {
    cmd: "/ip",
    aliases: [],
    label: "IP 地址",
    description: "IPv4 / IPv6 与端口地址",
    example: "/ip 192.168",
    icon: "globe",
    group: "content",
  },
  {
    cmd: "/json",
    aliases: [],
    label: "JSON",
    description: "合法 JSON 对象或数组",
    example: "/json host",
    icon: "braces",
    group: "content",
  },
  {
    cmd: "/path",
    aliases: [],
    label: "路径",
    description: "Windows / Unix 文件路径",
    example: "/path .png",
    icon: "folder-open",
    group: "content",
  },
  {
    cmd: "/email",
    aliases: [],
    label: "邮箱",
    description: "电子邮箱地址",
    example: "/email @gmail",
    icon: "mail",
    group: "content",
  },
  {
    cmd: "/color",
    aliases: ["/hex"],
    label: "色值",
    description: "HEX / RGB / HSL 颜色",
    example: "/color #256",
    icon: "palette",
    group: "type",
  },
  {
    cmd: "/text",
    aliases: ["/txt"],
    label: "文本",
    description: "仅文本条目",
    example: "/text 合同",
    icon: "file-text",
    group: "type",
  },
  {
    cmd: "/pin",
    aliases: [],
    label: "置顶",
    description: "仅置顶条目",
    example: "/pin",
    icon: "pin",
    group: "type",
  },
  {
    cmd: "/fav",
    aliases: ["/star", "/favorite"],
    label: "收藏",
    description: "仅收藏条目",
    example: "/fav /link",
    icon: "star",
    group: "type",
  },
  {
    cmd: "/unfav",
    aliases: ["/unfavorite"],
    label: "未收藏",
    description: "只看未收藏的记录，含未收藏的置顶项",
    example: "/unfav /grouped 发票",
    icon: "star-off",
    group: "type",
  },
  {
    cmd: "/grouped",
    aliases: ["/group"],
    label: "已分组",
    description: "属于至少一个分组的记录",
    example: "/grouped /fav",
    icon: "folder-open",
    group: "type",
  },
  {
    cmd: "/ungrouped",
    aliases: ["/ungroup"],
    label: "未分组",
    description: "尚未加入任何分组的记录",
    example: "/ungrouped 发票",
    icon: "folder",
    group: "type",
  },
];

const STATIC_LOOKUP = new Map<string, SlashCommand>();
for (const item of SLASH_COMMANDS) {
  if (item.template) continue;
  STATIC_LOOKUP.set(item.cmd, item);
  for (const alias of item.aliases) {
    STATIC_LOOKUP.set(alias, item);
  }
}

function daysInMonth(year: number, month: number): number {
  if (month === 2) {
    return (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0 ? 29 : 28;
  }
  return [4, 6, 9, 11].includes(month) ? 30 : 31;
}

function formatDateAtom(atom: string): string | null {
  if (atom === "today" || atom === "td") return "今天";
  if (atom === "yesterday" || atom === "yestoday" || atom === "yd") return "昨天";
  const parts = atom.split("-");
  if (parts.length < 1 || parts.length > 3) return null;
  if (!/^\d{4}$/.test(parts[0])) return null;
  const year = Number(parts[0]);
  if (year < 1970 || year > 2100) return null;
  if (parts.length === 1) return `${year}`;
  if (!/^\d{1,2}$/.test(parts[1])) return null;
  const month = Number(parts[1]);
  if (month < 1 || month > 12) return null;
  const mm = String(month).padStart(2, "0");
  if (parts.length === 2) return `${year}-${mm}`;
  if (!/^\d{1,2}$/.test(parts[2])) return null;
  const day = Number(parts[2]);
  if (day < 1 || day > daysInMonth(year, month)) return null;
  const dd = String(day).padStart(2, "0");
  return `${year}-${mm}-${dd}`;
}

function splitDateRange(lower: string): [string, string] | null {
  const dots = lower.indexOf("..");
  if (dots >= 0) {
    const right = lower.slice(dots + 2);
    return right.includes("..") ? null : [lower.slice(0, dots), right];
  }
  if (lower.startsWith("todayto")) {
    const rest = lower.slice(7);
    return !rest.includes("to") || rest === "today" || rest === "yestoday" ? ["today", rest] : null;
  }
  if (lower.startsWith("yestodayto")) {
    const rest = lower.slice(10);
    return !rest.includes("to") || rest === "today" || rest === "yestoday" ? ["yestoday", rest] : null;
  }
  const to = lower.indexOf("to");
  if (to >= 0) {
    if (to === 0 && lower === "today") return null;
    if (lower === "to") return null;
    const left = lower.slice(0, to);
    const right = lower.slice(to + 2);
    if (!right.includes("to") || right === "today" || right === "yestoday") {
      return [left, right];
    }
  }
  return null;
}

function parseDynamicDateLabel(body: string): string | null {
  if (/^\d+d$/.test(body)) {
    const days = Number(body.slice(0, -1));
    if (days >= 1 && days <= 3650) return `近 ${days} 天`;
    return null;
  }
  const range = splitDateRange(body);
  if (range) {
    const [left, right] = range;
    if (!left && !right) return null;
    const startLabel = left ? formatDateAtom(left) : null;
    const endLabel = right ? formatDateAtom(right) : null;
    if (left && !startLabel) return null;
    if (right && !endLabel) return null;
    if (startLabel && endLabel) return `${startLabel} 至 ${endLabel}`;
    if (startLabel) return `${startLabel} 起`;
    return `截至 ${endLabel}`;
  }
  return formatDateAtom(body);
}

function recognizeToken(token: string): { canonical: string; label: string; icon: CommandIconName } | null {
  if (!token.startsWith("/") || token.length < 2) return null;
  const body = token.slice(1);
  if (body.includes("/")) return null;
  const lower = token.toLowerCase();
  if (lower.startsWith("/app:") && lower.length > 5) {
    return { canonical: lower, label: "来源 " + token.slice(5), icon: "folder-open" };
  }
  const size = /^\/size([<>])(\d+)([kmg]i?b|b)?$/.exec(lower);
  if (size) {
    const unit = size[3]?.[0] ?? "b";
    const bytes = Number(size[2]) * 1024 ** "bkmg".indexOf(unit);
    if (!Number.isSafeInteger(bytes)) return null;
    return { canonical: lower, label: `${size[1]} ${size[2]} ${(size[3] || "b").toUpperCase()}`, icon: "file-text" };
  }
  const staticCmd = STATIC_LOOKUP.get(lower);
  if (staticCmd) {
    return { canonical: staticCmd.cmd, label: staticCmd.label, icon: staticCmd.icon };
  }
  const dateLabel = parseDynamicDateLabel(lower.slice(1));
  if (dateLabel) {
    return { canonical: lower, label: dateLabel, icon: "calendar" };
  }
  return null;
}

function hasFilter(active: ActiveFilterToken[]) {
  return active.some((token) => !["/freq", "/old", "/large"].includes(token.canonical));
}

export function parseSearchState(query: string): SearchState {
  if (!query) {
    return { active: [], pending: null, keyword: "", escaped: false, clean: false, cleanToken: null };
  }

  let pos = 0;
  while (pos < query.length && /\s/.test(query[pos])) pos++;
  if (query.slice(pos).startsWith("//")) {
    return {
      active: [],
      pending: null,
      keyword: query.slice(pos + 1),
      escaped: true,
      clean: false,
      cleanToken: null,
    };
  }

  const active: ActiveFilterToken[] = [];
  let pending: PendingSlash | null = null;
  let cleanToken: TokenSpan | null = null;

  while (pos < query.length) {
    while (pos < query.length && /\s/.test(query[pos])) pos++;
    if (pos >= query.length) break;
    if (query[pos] !== "/") break;
    if (active.length > 0 && query.slice(pos).startsWith("//")) {
      return {
        active,
        pending: null,
        keyword: query.slice(pos + 1),
        escaped: true,
        clean: false,
        cleanToken: null,
      };
    }
    let end = pos;
    while (end < query.length && !/\s/.test(query[end])) end++;
    const token = query.slice(pos, end);
    if (active.length > 0 && token.toLowerCase() === "/clean") {
      cleanToken = { start: pos, end };
      pos = end;
      continue;
    }
    const recognized = recognizeToken(token);
    if (recognized) {
      active.push({
        raw: token,
        canonical: recognized.canonical,
        label: recognized.label,
        icon: recognized.icon,
        start: pos,
        end,
      });
      pos = end;
      continue;
    }
    const dedup = !active.length && token.toLowerCase() === DEDUP_COMMAND.cmd && !query.slice(end).trim();
    if (dedup || (end === query.length && !token.slice(1).includes("/"))) {
      pending = {
        start: pos,
        end,
        text: token,
        looksLikeDate: /^\/\d/.test(token) || /^\/to/i.test(token),
      };
    }
    break;
  }

  let keyword = pending ? "" : active.length > 0 ? query.slice(pos).trimStart() : query;
  if (!pending && active.length > 0 && !cleanToken) {
    let kwStart = pos;
    while (kwStart < query.length && /\s/.test(query[kwStart])) kwStart++;
    const trimmedRight = query.slice(kwStart).replace(/\s+$/, "");
    if (/^clean$/i.test(trimmedRight)) {
      cleanToken = { start: kwStart, end: kwStart + trimmedRight.length };
      keyword = "";
    } else {
      const m = /^(.*?)(\s+)(\/?clean)$/i.exec(trimmedRight);
      if (m) {
        const cleanStart = kwStart + m[1].length + m[2].length;
        cleanToken = { start: cleanStart, end: kwStart + trimmedRight.length };
        keyword = m[1].trimEnd();
      }
    }
  }

  const clean = Boolean(cleanToken && hasFilter(active));
  return { active, pending, keyword, escaped: false, clean, cleanToken: clean ? cleanToken : null };
}

// A sort alone doesn't enable clean. Check what the same raw input would mean
// after adding a real filter, including a previously literal /clean prefix.
export function quickFilterBlock(query: string, state: SearchState): string {
  if (state.clean) return "请先取消清理预览";
  if (/(?:^|[\s\u0085])\/?clean(?=$|[\s\u0085])/i.test(query) &&
      (/^\s*\/clean(?:\s|$)/i.test(query) || parseSearchState(`/img ${query}`).clean ||
       /[\u0085\uFEFF]/.test(query))) {
    // Rust and JS disagree on NEL and BOM as token separators.
    return '添加筛选可能开启清理，请用双引号包住要搜索的 clean 或 /clean';
  }
  return state.pending ? "请先补全指令，或用 // 搜索以 / 开头的文字" : "";
}

const QUICK_FILTERS = ["/img", "/ocr", "/text", "/note", "/link", "/template",
  "/fav", "/unfav", "/grouped", "/ungrouped", "/pin"]
  .map(cmd => STATIC_LOOKUP.get(cmd)!);

const OPPOSITE = new Map([
  ["/fav", "/unfav"], ["/unfav", "/fav"],
  ["/grouped", "/ungrouped"], ["/ungrouped", "/grouped"],
]);

function isTextFilter(cmd: string) {
  return cmd === "/text" || cmd === "/template" || cmd === "/color" || STATIC_LOOKUP.get(cmd)?.group === "content";
}

function conflicts(a: string, b: string) {
  return OPPOSITE.get(a) === b ||
    ((a === "/img" || a === "/ocr") && isTextFilter(b)) ||
    ((b === "/img" || b === "/ocr") && isTextFilter(a)) ||
    (a === "/note" && b === "/ocr") || (a === "/ocr" && b === "/note");
}

export function quickFilterOptions(query: string, state: SearchState) {
  return QUICK_FILTERS.map(item => {
    const matches = state.active.filter(token => token.canonical === item.cmd);
    const active = matches.length > 0;
    const conflict = !active && state.active.find(token => conflicts(item.cmd, token.canonical));
    // Edit only the prefix. Rebuilding from keyword would lose //, quotes,
    // spelling of aliases and the user's spacing. Remove duplicate aliases together.
    const next = active
      ? matches.reduceRight((raw, token) => raw.slice(0, token.start) + raw.slice(token.end).trimStart(), query)
      : `${item.cmd} ${query}`;
    return { item, active, conflict: conflict ? conflict.raw : "", next };
  });
}

export function filterSuggestions(state: SearchState): SlashCommand[] {
  if (!state.pending) return [];
  const needle = state.pending.text.toLowerCase();
  const excluded = new Set(state.active.map((t) => t.canonical));
  for (const token of state.active) {
    const opposite = OPPOSITE.get(token.canonical);
    if (opposite) excluded.add(opposite);
  }
  const pool = SLASH_COMMANDS.filter((item) => item.template || !excluded.has(item.cmd));
  if (!state.active.length && !state.clean) pool.push(DEDUP_COMMAND);
  if (hasFilter(state.active) && !state.clean) {
    pool.push(CLEAN_COMMAND);
  }
  if (needle === "/") return pool;
  const body = needle.slice(1);
  return pool.filter((item) => {
    if (item.template) {
      if (item.aliases.some((alias) => alias.toLowerCase().startsWith(needle))) return true;
      if (item.label.toLowerCase().includes(body)) return true;
      const prefix = item.insertText?.toLowerCase();
      return Boolean(prefix && prefix.startsWith(needle) && needle.length < prefix.length);
    }
    if (item.cmd.toLowerCase().startsWith(needle)) return true;
    if (item.aliases.some((alias) => alias.toLowerCase().startsWith(needle))) return true;
    if (item.label.toLowerCase().includes(body)) return true;
    return false;
  });
}

export function applySuggestion(query: string, pending: PendingSlash, item: SlashCommand): string {
  const insert = item.insertText ?? `${item.cmd} `;
  return query.slice(0, pending.start) + insert + query.slice(pending.end);
}

export function removeActiveToken(query: string, token: TokenSpan): string {
  let start = token.start;
  let end = token.end;
  if (end < query.length && /\s/.test(query[end])) {
    while (end < query.length && /\s/.test(query[end])) end++;
  } else if (start > 0 && /\s/.test(query[start - 1])) {
    while (start > 0 && /\s/.test(query[start - 1])) start--;
  }
  return (query.slice(0, start) + query.slice(end)).replace(/^\s+/, "");
}
