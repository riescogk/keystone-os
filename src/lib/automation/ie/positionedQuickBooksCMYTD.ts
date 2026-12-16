import type { PdfIEExtractionResult, PdfIELineItem } from "./extractPdfIE";

export interface QuickBooksCMYTDPage {
  items: Array<{ text: string; x: number; y: number }>;
}

type Item = QuickBooksCMYTDPage["items"][number];

function visualRows(page: QuickBooksCMYTDPage): Item[][] {
  const rows: Item[][] = [];
  for (const item of [...page.items].sort((a,b) => a.y - b.y || a.x - b.x)) {
    if (!item.text.trim()) continue;
    const last = rows[rows.length - 1];
    if (last && Math.abs(last[0].y - item.y) <= 1.5) {
      last.push(item);
    } else {
      rows.push([item]);
    }
  }
  return rows.map(row => row.sort((a,b) => a.x - b.x));
}

const title = /^Profit\s*&\s*Loss\s*CM\s*&\s*YTD$/i;
const annualHeader = /^Jan\s*[-–]\s*Dec\s+(\d{2}|\d{4})$/i;
const money = /^(?:\([\d,]+\.\d{2}\)|-?[\d,]+\.\d{2})$/;
const coded = /^(Total\s+)?(\d{4,8}(?:\s+\d+)?)\s*[·•ꞏ]\s*(.+)$/i;

function cents(value: string): number {
  const negative = value.startsWith("(") || value.startsWith("-");
  const digits = value.replace(/[^\d]/g, "");
  const n = Number(digits);
  if (!Number.isSafeInteger(n)) throw new Error("QuickBooks CM & YTD: invalid amount.");
  return negative ? -n : n;
}

function fail(message: string): never {
  throw new Error("QuickBooks CM & YTD: " + message);
}

export function isQuickBooksCMYTD(pages: string[]): boolean {
  return pages.some(page => /\bProfit\s*&\s*Loss\s*CM\s*&\s*YTD\b/i.test(page));
}

/** Strict, full calendar year only; don't mistake the December or November amount for annual YTD. */
export function parseQuickBooksCMYTD(pages: QuickBooksCMYTDPage[]): PdfIEExtractionResult {
  if (!pages.length) fail("No pages.");
  const visualPages = pages.map(visualRows);
  const first = visualPages[0];
  const titleAt = first.findIndex(row => row.some(item => title.test(item.text.trim())));
  if (titleAt < 1) fail("Cannot identify report title and property.");
  const propertyLine = first[titleAt - 1].filter(item => !/^\d{1,2}:\d{2}\s*[AP]M$/i.test(item.text.trim())).map(item => item.text.trim()).join(" ");
  // DBA identifies the property's trading name; remove a trailing legal suffix only.
  const propertyName = propertyLine.split(/\s+(?:dba|d\/b\/a)\s+/i).pop()!
    .replace(/,?\s+LLC\.?$/i, "").trim();
  if (!propertyName) fail("Cannot identify property.");
  const period = first[titleAt + 1]?.map(i => i.text.trim()).find(s => /^December\s+(?:19|20)\d{2}$/i.test(s));
  if (!period) fail("Only a December full-calendar-year report is supported.");
  const year = period.slice(-4);
  const rows: PdfIELineItem[] = [];
  const sections = ["Income", "Expense", "Other Income", "Other Expense"] as const;
  type Section = typeof sections[number];
  const sectionTotals = new Map<string, number>();
  const computed = new Map<string, number>();
  const groups: Array<{code: string; name: string; sum: number}> = [];
  const totals = new Map<string, number>();
  let section: Section | undefined;
  let layout: number | undefined;
  let detailCount = 0;
  function checkEquals(label: string, actual: number, expected: number) {
    if (actual !== expected) fail(label + " does not reconcile to the line items.");
  }
  function add(name: string, code: string | null, amount: number) {
    rows.push({accountCode: code, name, values: [amount / 100]});
  }

  for (const [pageIndex, page] of visualPages.entries()) {
    const headers = page.map((row, index) => ({row,index})).filter(({row}) => row.some(item => annualHeader.test(item.text.trim())));
    if (headers.length !== 1) fail("Missing or ambiguous annual column on page " + (pageIndex + 1) + ".");
    const {row: header,index: headerIndex} = headers[0];
    const headerYear = header[header.length - 1].text.trim().match(annualHeader)?.[1];
    if (!headerYear || (headerYear !== year && headerYear !== year.slice(-2))) fail("YTD year mismatch.");
    const monthColumns = header.slice(0,-1).map(item=>item.text.trim());
    const validMonthlyHeaders = monthColumns.length === 0 || (
      monthColumns.length === 2 &&
      monthColumns[0].match(/^Dec\s+(\d{2}|\d{4})$/i)?.[1] === headerYear &&
      monthColumns[1].match(/^Nov\s+(\d{2}|\d{4})$/i)?.[1] === headerYear
    );
    if (!validMonthlyHeaders) fail("Unrecognized monthly column layout.");
    const expectedCount = header.length;
    if (layout !== undefined && layout !== expectedCount) fail("Column layout changes within report.");
    layout = expectedCount;

    let footerSeen = false;
    for (const row of page.slice(headerIndex + 1)) {
      const parts = row.map(item=>item.text.trim());
      const footer = parts.join(" ").match(/^Page\s+(\d+)\s+of\s+(\d+)$/i);
      if (footer) {
        if (+footer[1] !== pageIndex + 1 || +footer[2] !== pages.length || footerSeen) fail("Page sequence mismatch.");
        footerSeen = true;
        continue;
      }
      if (footerSeen) fail("Unexpected text below page footer.");
      if (totals.has("Net Income")) fail("Unexpected row after Net Income.");
      let end = parts.length;
      while (end > 0 && money.test(parts[end - 1])) end--;
      const amounts = parts.slice(end);
      const label = parts.slice(0,end).join(" ").replace(/\s+/g," ").trim();
      const account = label.match(coded);
      if (!amounts.length) {
        if (sections.includes(label as Section)) {
          if (section || groups.length || sectionTotals.has(label)) fail("Unexpected section: " + label);
          section = label as Section;
          computed.set(section,0);
        } else if (label === "Ordinary Income/Expense" || label === "Other Income/Expense") {
          if (section || groups.length) fail("Unexpected section transition.");
        } else if (account && !account[1] && section) {
          groups.push({code: account[2],name: account[3],sum: 0});
        } else {
          fail("Unrecognized or missing amount on row: " + label);
        }
        continue;
      }
      if (amounts.length !== expectedCount || !label) fail("Unexpected number of amounts on row: " + label);
      const amount = cents(amounts[amounts.length - 1]);
      if (account) {
        if (!section) fail("Account outside income/expense section.");
        const [,subtotal,code,name] = account;
        if (subtotal) {
          const group = groups.pop();
          if (!group || group.code !== code || group.name !== name) fail("Unmatched subtotal: " + label);
          checkEquals(label, amount, group.sum);
          add("Total " + name, null, amount);
        } else {
          computed.set(section,(computed.get(section) ?? 0) + amount);
          for (const group of groups) group.sum += amount;
          add(name,code,amount);
          detailCount++;
        }
        continue;
      }
      const sectionForTotal = sections.find(s => label === "Total " + s);
      if (sectionForTotal) {
        if (section !== sectionForTotal || groups.length || sectionTotals.has(sectionForTotal)) fail("Unexpected subtotal: " + label);
        checkEquals(label, amount, computed.get(sectionForTotal) ?? 0);
        sectionTotals.set(sectionForTotal,amount);
        section = undefined;
      } else if (["Gross Profit","Net Ordinary Income","Net Other Income","Net Income"].includes(label)) {
        if (section || groups.length) fail("Unexpected total: " + label);
      } else {
        fail("Unrecognized valued row: " + label);
      }
      if (totals.has(label)) fail("Duplicate total: " + label);
      totals.set(label,amount);
      add(label,null,amount);
    }
    if (!footerSeen) fail("Missing page footer on page " + (pageIndex + 1) + ".");
  }
  if (section || groups.length || !detailCount) fail("Report is incomplete.");
  const need = (label: string) => totals.get(label) ?? fail("Missing " + label + ".");
  const income = need("Total Income"), expense = need("Total Expense");
  checkEquals("Gross Profit",need("Gross Profit"),income);
  const noi = need("Net Ordinary Income");
  checkEquals("Net Ordinary Income",noi,income-expense);
  const hasOther = sectionTotals.has("Other Income") || sectionTotals.has("Other Expense");
  const netOther = hasOther ? need("Net Other Income") : totals.get("Net Other Income") ?? 0;
  checkEquals("Net Other Income",netOther,(sectionTotals.get("Other Income") ?? 0)-(sectionTotals.get("Other Expense") ?? 0));
  checkEquals("Net Income",need("Net Income"),noi+netOther);
  return {propertyName,reportType:"annual",labels:[year],rows,pageCount:pages.length,warnings:[],sourceFormat:"quickbooks-cm-ytd"};
}
