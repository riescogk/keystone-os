import type { PdfIEExtractionResult, PdfIELineItem } from "./extractPdfIE";

type Page = { items: { text: string; x: number; y: number }[] };

export function isHudIE(pages: string[]) {
  const text = pages.join(" ").replace(/\s+/g, " ");
  return (/HUD\s+PROJECT\s+NO/i.test(text) && /STATEMENTS\s+OF\s+ACTIVITIES/i.test(text)
    && /DBA:/i.test(text) && /YEARS ENDED DECEMBER 31/i.test(text)) ||
    (/Rolling Twelve Months Operating Report/i.test(text) && /HUD\d+\.\d{4}\.\d{4}/i.test(text));
}

function lines(page: Page) {
  const groups: Page["items"][] = [];
  for (const item of [...page.items].sort((a,b) => a.y - b.y)) {
    const last = groups[groups.length - 1];
    if (last && item.y - last[0].y < 1.5) last.push(item);
    else groups.push([item]);
  }
  return groups.map(group => group.sort((a,b) => a.x - b.x)
    .map(i => i.text).join(" ").replace(/\s+/g, " ").trim());
}

function amount(token: string) {
  if (token === "-") return 0;
  if (!/^(?:\([\d,]+(?:\.\d{2})?\)|-?[\d,]+(?:\.\d{2})?)$/.test(token))
    throw new Error("Invalid HUD amount: " + token);
  const n = Number(token.replace(/,/g, "").replace("(", "-").replace(")", ""));
  if (!Number.isFinite(n)) throw new Error("Invalid HUD number");
  return n;
}

function rollingLabel(line: string) {
  const dates = line.match(/\d\d\/\d\d\/\d{4}/g) ?? [];
  if (dates.length !== 12) throw new Error("Expected twelve HUD month endings.");
  const months = dates.map(date => {
    const [m,d,y] = date.split("/").map(Number);
    if (m < 1 || m > 12 || d !== new Date(Date.UTC(y,m,0)).getUTCDate())
      throw new Error("Invalid HUD month ending " + date);
    return y * 12 + m - 1;
  });
  if (months.some((m,i) => m !== months[0] - i))
    throw new Error("Expected descending consecutive HUD months.");
  const month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")[months[0] % 12];
  return "T12 " + month + " '" + dates[0].slice(-2);
}

export function parseHudIE(pages: Page[]): PdfIEExtractionResult {
  const sheets = pages.map(lines);
  const annual = sheets[0].some(l => /^DBA:/i.test(l));
  const rows: PdfIELineItem[] = [];
  let propertyName = "";
  let labels: string[] = [];
  let header = "";
  for (const sheet of sheets) {
    const start = sheet.findIndex(l => annual ? /^\d{4} \d{4}$/.test(l) : /^\d\d\/\d\d\/\d{4}/.test(l));
    const property = annual ? sheet.find(l => /^DBA:/i.test(l))?.slice(4).trim()
      : sheet[0].split(/\s+T\/A\s+/i).pop()?.trim();
    if (!property || start < 0 || (header && (property !== propertyName || header !== sheet[start])))
      throw new Error("Missing or inconsistent HUD property or dates.");
    propertyName = property;
    header = sheet[start];
    labels = annual ? header.split(" ") : [rollingLabel(header)];
    if (annual && Number(labels[0]) !== Number(labels[1]) + 1)
      throw new Error("Expected consecutive HUD annual years.");
    if (!annual && !/^(Actual ){12}Total$/i.test(sheet[start + 1]))
      throw new Error("Expected twelve actuals and a total.");
    let prev: PdfIELineItem | undefined;
    for (const line of sheet.slice(start + (annual ? 1 : 2))) {
      if (annual) {
        if (!/^\d{4}\b/.test(line)) continue;
        const match = line.match(/^(\d{4}(?: [NT])?) (.+?) (?:\$ )?(\S+) (?:\$ )?(\S+)$/);
        if (!match) throw new Error("Incomplete HUD account: " + line);
        const [,accountCode,name,a,b] = match;
        if (rows.some(r => r.accountCode === accountCode))
          throw new Error("Repeated HUD account " + accountCode);
        // Embedded dollar breakdowns describe only the newer year.
        const label = name.replace(/\s+\([^()]*\$[^()]*\)$/, "");
        rows.push({accountCode,name:label,values:[amount(a),amount(b)]});
        continue;
      }
      if (/^Created on:/i.test(line)) break;
      const fields = line.split(" ");
      if (!/\.\d{2}\)?$/.test(line)) {
        if (/^HUD\d|[\d,]+\.\d{2}\b/.test(line)) throw new Error("Incomplete HUD row: " + line);
        if (prev && (prev.name.endsWith("-") || /[a-z]/.test(line) || line === "ACTIVITY"))
          prev.name = prev.name.endsWith("-") ? prev.name.slice(0,-1) + line : prev.name + " " + line;
        prev = undefined;
        continue;
      }
      const values = fields.splice(-13).map(amount);
      const total = values.pop();
      const name = fields.join(" ");
      if (!name || values.length !== 12 || total === undefined ||
          values.reduce((sum,v) => sum + Math.round(v*100),0) !== Math.round(total*100))
        throw new Error("HUD monthly values do not reconcile: " + name);
      const coded = name.match(/^(HUD\d+\.\d{4}\.\d{4}) - (.+)$/);
      if (!coded && !/^(TOTAL|NET) /.test(name)) throw new Error("Unknown HUD row: " + name);
      prev = {accountCode:coded?.[1] ?? null,name:coded?.[2] ?? name,values:[total]};
      rows.push(prev);
    }
  }
  const required = annual ? ["5000 T","3247"] : ["TOTAL INCOME","TOTAL EXPENSES","NET INCOME"];
  if (!required.every(key => rows.some(r => (annual ? r.accountCode : r.name) === key)))
    throw new Error("Incomplete HUD report. Check all pages.");
  return {propertyName,labels,rows,reportType:annual ? "annual" : "t12",
    sourceFormat:"hud-ie",pageCount:pages.length,warnings:[]};
}
