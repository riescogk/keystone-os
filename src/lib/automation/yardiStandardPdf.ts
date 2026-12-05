/** Narrow, deterministic parsers for Yardi's standard (non-lease-charge) reports.
 * Inputs are page text with physical row boundaries preserved. No external I/O.
 */
const money = String.raw`(?:\(?-?\$?\d[\d,]*\.\d{2}\)?)`;
const pct = String.raw`(?:\(?-?\d[\d,]*\.\d{2}\)?%?)`;
function amount(value: string): number {
  const negative = value.startsWith('(');
  const n = Number(value.replace(/[,$()%]/g, ''));
  if (!Number.isFinite(n)) throw new Error(`Invalid Yardi number: ${value}`);
  return negative ? -Math.abs(n) : n;
}
const linesOf = (pages: string[]) => pages.flatMap(p => p.split(/\r?\n/)).map(l => l.replace(/\s+/g, ' ').trim()).filter(Boolean);
const cents = (n: number) => Math.round(n * 100);
const label = (i: number): string => {
  let n = i + 1, s = '';
  while (n > 0) { n--; s = String.fromCharCode(65 + n % 26) + s; n = Math.floor(n / 26); }
  return s;
};
export function isYardiStandardRentRoll(pages: string[]): boolean {
  const text = pages.join(' ').replace(/\s+/g, ' ').toLowerCase();
  return !text.includes('rent roll with lease charges') && text.includes('rent roll') &&
    /current\s*\/\s*notice\s*\/\s*vacant tenants/.test(text) && text.includes('actual rent') &&
    text.includes('subsidy') && text.includes('summary groups') && /property\s*=/.test(text);
}
export interface YardiRentDetail {
  section: 'Current/Notice/Vacant' | 'Future/Applicant';
  unit: string; sqft: number; residentName: string; actualRent: number; actualRentPerSqft: number;
  subsidy: number; tenantDeposit: number; otherDeposit: number; misc: number; miscPerSqft: number;
  moveIn: string | null; leaseExpiration: string | null; moveOut: string | null; balance: number;
}
export function parseYardiStandardRentRoll(pages: string[]) {
  const lines = linesOf(pages);
  const propertyName = lines.find(l => /^Property\s*=/i.test(l))?.replace(/^Property\s*=\s*/i, '') ?? '';
  const asOfDate = lines.find(l => /^As Of\s*=/i.test(l))?.match(/\d{1,2}\/\d{1,2}\/\d{4}/)?.[0] ?? '';
  if (!propertyName || !asOfDate) throw new Error('Yardi Rent Roll: property or as-of date missing.');
  const date = String.raw`\d{1,2}\/\d{1,2}\/\d{4}`;
  const rowPattern = new RegExp(`^(\\S+)\\s+(${money})\\s+(.+?)\\s+(${money})\\s+(${money})\\s+(${money})\\s+(${money})\\s+(${money})\\s+(${money})\\s+(${money})(?:\\s+(${date}))?(?:\\s+(${date}))?(?:\\s+(${date}))?\\s+(${money})$`);
  const summaryPattern = new RegExp(`^Current\\s*\\/\\s*Notice\\s*\\/\\s*Vacant Tenants\\s+(${money})\\s+(${money})\\s+(${money})\\s+(${money})\\s+(${money})\\s+(${money})\\s+(\\d[\\d,]*)\\s+(${pct})\\s+(${pct})\\s+(${money})$`, 'i');
  const detail: YardiRentDetail[] = [];
  let section: YardiRentDetail['section'] | null = null;
  for (const line of lines) {
    if (/^Current\s*\/\s*Notice\s*\/\s*Vacant Tenants$/i.test(line)) { section = 'Current/Notice/Vacant'; continue; }
    if (/^Future Tenants\s*\/\s*Applicants$/i.test(line)) { section = 'Future/Applicant'; continue; }
    if (/^Total\s|^Summary Groups\b/i.test(line)) { section = null; continue; }
    if (!section) continue;
    const m = line.match(rowPattern);
    if (!m) continue;
    const [, unit, sqft, resident, rent, perSqft, subsidy, deposit, other, misc, miscSqft, moveIn, lease, moveOut, balance] = m;
    if (moveIn && !lease) throw new Error(`Yardi Rent Roll: ambiguous single date for unit ${unit}; no workbook generated.`);
    detail.push({section, unit, sqft: amount(sqft), residentName: /^vacant$/i.test(resident) ? 'VACANT' : resident,
      actualRent: amount(rent), actualRentPerSqft: amount(perSqft), subsidy: amount(subsidy), tenantDeposit: amount(deposit),
      otherDeposit: amount(other), misc: amount(misc), miscPerSqft: amount(miscSqft),
      moveIn: moveIn ?? null, leaseExpiration: lease ?? null, moveOut: moveOut ?? null, balance: amount(balance)});
  }
  const current = detail.filter(r => r.section === 'Current/Notice/Vacant');
  const summary = lines.map(l => l.match(summaryPattern)).find(m => m !== null);
  if (!summary) throw new Error('Yardi Rent Roll: current-unit summary could not be read; no workbook generated.');
  if (!current.length || new Set(current.map(r => r.unit.toLowerCase())).size !== current.length) throw new Error('Yardi Rent Roll: missing or duplicate physical units.');
  if (current.some(r => r.sqft <= 0)) throw new Error('Yardi Rent Roll: invalid square footage.');
  const checks: [string, number, number][] = [
    ['unit count', current.length, amount(summary[7])],
    ['square footage', current.reduce((s,r) => s+r.sqft,0), amount(summary[1])],
    ['actual rent', current.reduce((s,r) => s+r.actualRent,0), amount(summary[2])],
    ['subsidy', current.reduce((s,r) => s+r.subsidy,0), amount(summary[3])],
    ['tenant deposits', current.reduce((s,r) => s+r.tenantDeposit,0), amount(summary[4])],
    ['other deposits', current.reduce((s,r) => s+r.otherDeposit,0), amount(summary[5])],
    ['miscellaneous charges', current.reduce((s,r) => s+r.misc,0), amount(summary[6])],
  ];
  for (const [name, actual, expected] of checks) if (cents(actual) !== cents(expected)) throw new Error(`Yardi Rent Roll validation failed: ${name}: extracted ${actual.toFixed(2)}, source ${expected.toFixed(2)}. No workbook generated.`);
  const occupied = current.filter(r => !/VACANT|MODEL/i.test(r.residentName)).length;
  const reportedOccupancy = amount(summary[8]);
  if (Math.abs(100 * occupied / current.length - reportedOccupancy) > 0.011) throw new Error('Yardi Rent Roll validation failed: occupied unit percentage does not match the source summary.');
  const warnings = ['Yardi standard Rent Roll: floor plans are not provided; unit types are inferred from square footage.',
    'Market rent and charge codes are not provided. Actual Rent is used directly with the generated charge label rent; subsidies are retained separately and are not added to rent.'];
  const future = detail.filter(r => r.section === 'Future/Applicant');
  const futureSummary = lines.map(l => l.match(summaryPattern.source.replace('^Current\\s*\\/\\s*Notice\\s*\\/\\s*Vacant Tenants', '^Future Tenants\\s*\\/\\s*Applicants'))).find(m => m !== null);
  if (futureSummary && future.length !== amount(futureSummary[7])) throw new Error('Yardi Rent Roll: future applicant count does not match the source summary.');
  if (future.length) warnings.push(`${future.length} future tenant/applicant row(s) excluded from the clean rent roll.`);
  const sizes = [...new Set(current.map(r => r.sqft))].sort((a,b) => a-b);
  const units = current.map(r => ({unit:r.unit, unitType:label(sizes.indexOf(r.sqft)), sqft:r.sqft, residentName:r.residentName,
    marketRent:null, chargeCode:'rent', rentAmount:r.actualRent}));
  return {propertyName, asOfDate, units, warnings, yardiDetails:detail};
}
export function isYardiStandardIE(pages: string[]): boolean {
  const text = pages.join(' ').replace(/\s+/g, ' ').toLowerCase();
  return text.includes('ysi standard income statement') && text.includes('period to date') && text.includes('year to date') && text.includes('account');
}
export function parseYardiStandardIE(pages: string[]) {
  const lines = linesOf(pages);
  const periodIndex = lines.findIndex(l => /^Period\s*=/i.test(l));
  const period = lines[periodIndex]?.match(/^Period\s*=\s*Jan(?:uary)?\s+(\d{4})\s*[-–]\s*Dec(?:ember)?\s+(\d{4})$/i);
  if (!period || period[1] !== period[2]) throw new Error('Yardi YSI Income Statement: only full Jan–Dec calendar-year statements are supported; YTD is not necessarily a rolling 12-month figure.');
  const propertyName = lines[periodIndex-1];
  if (!propertyName || /^Income Statement/i.test(propertyName)) throw new Error('Yardi YSI Income Statement: property name missing.');
  const year = period[1];
  const pattern = new RegExp(`^(.+?)\\s+(${money})\\s+(${pct})\\s+(${money})\\s+(${pct})$`);
  const rows: {accountCode: string | null; name: string; values: (number|null)[]}[] = [];
  const warnings: string[] = [];
  let section: 'income'|'expenses'|null = null;
  let income = 0, expenses = 0;
  const totals = new Map<string,number>();
  let done = false;
  for (const line of lines) {
    if (/^INCOME$/i.test(line)) { section = 'income'; continue; }
    if (/^EXPENSES$/i.test(line)) { section = 'expenses'; continue; }
    if (!section || done) continue;
    const m = line.match(pattern);
    if (!m) {
      // If a line appears to contain financial values but not all four columns, do not silently drop it.
      if (new RegExp(`${money}\\s+${pct}$`).test(line)) throw new Error(`Yardi YSI Income Statement: unable to read all PTD/YTD columns for ${line.slice(0,100)}.`);
      continue;
    }
    const [, name, , , ytd] = m;
    const value = amount(ytd);
    rows.push({accountCode:null,name,values:[value]});
    const key = name.toLowerCase();
    if (['total income','total expenses','net income'].includes(key)) {
      if (totals.has(key)) throw new Error(`Yardi YSI Income Statement: duplicate ${name}.`);
      totals.set(key,value);
    }
    if (!/^(total|net)(\s|$)/i.test(name)) {
      if (section === 'income') income += cents(value); else expenses += cents(value);
    }
    if (key === 'net income') done = true;
  }
  const ti=totals.get('total income'), te=totals.get('total expenses'), ni=totals.get('net income');
  if (ti === undefined || te === undefined || ni === undefined || !rows.length) throw new Error('Yardi YSI Income Statement: required income, expense or net income total missing.');
  for (const [name, calculated, printed] of [['income',income,cents(ti)],['expenses',expenses,cents(te)],['net income',cents(ti)-cents(te),cents(ni)]] as const) {
    if (calculated !== printed) {
      const difference = (calculated-printed)/100;
      const badDebt = name === 'income' ? rows.find(r => /^bad debt expense$/i.test(r.name))?.values[0] : null;
      const hint = badDebt && cents(2*badDebt) === calculated-printed ? ' Reversing the printed Bad Debt Expense sign would reconcile this difference; confirm with the source owner.' : '';
      warnings.push(`Yardi YSI ${year}: ${name} reconciliation difference $${difference.toFixed(2)} (calculated $${(calculated/100).toFixed(2)}, reported $${(printed/100).toFixed(2)}). Original YTD amounts preserved.${hint}`);
    }
  }
  return {propertyName, reportType:'annual' as const, labels:[year], rows, warnings, sourceFormat:'yardi-standard-ysi' as const};
}
