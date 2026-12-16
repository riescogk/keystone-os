import type { PositionedItem, PositionedPage } from "./positionedOneSite";

/**
 * OneSite landscape Rent Roll Detail, numeric physical IDs and digit-leading
 * floorplans (e.g. 1A, 1AA, 2C1). The PDF content stream is not in column
 * order. Distinct floorplans can have identical area, and the summary can
 * span multiple pages. Keep this parser isolated from the legacy layouts.
 */
const planPattern = /^\d+[A-Z]+\d*$/i;
const unitPattern = /^\d+$/;
const occupied = (s: string) => /^Occupied(?:-NTV(?:L|-Leased)?)?$/i.test(s);
const vacant = (s: string) => /^Vacant(?:-Leased)?$/i.test(s);
const future = (s: string) => /^(?:Applicant|Former|Pending renewal)$/i.test(s);
const compact = (s: string) => s.replace(/\s+/g, "");
const fail = (message: string): never => {
  throw new Error(`OneSite numeric rent roll validation failed: ${message}. No workbook was generated.`);
};
const col = (row: PositionedItem[], lo: number, hi: number) =>
  row.filter(i => i.x >= lo && i.x < hi).sort((a,b) => a.x-b.x).map(i => i.text).join(" ").trim();
function cents(s: string): number | null {
  const t = compact(s).replace(/[$,*]/g, "");
  if (!/^(?:-?\d+(?:\.\d{2})?|\(\d+(?:\.\d{2})?\))$/.test(t)) return null;
  return Math.round(Number(t.replace(/^\((.*)\)$/, "-$1")) * 100);
}
function integer(s: string): number | null {
  const t = compact(s).replace(/,/g, "");
  return /^\d+$/.test(t) ? Number(t) : null;
}
function rows(items: PositionedItem[]): PositionedItem[][] {
  const result: PositionedItem[][] = [];
  for (const item of [...items].sort((a,b) => a.y-b.y || a.x-b.x)) {
    const last = result[result.length-1];
    if (last && item.y-last[0].y <= 3.2) last.push(item);
    else result.push([item]);
  }
  return result;
}
function normalized(page: PositionedPage) {
  return page.items.map(i => ({ text: i.text.trim(), x: i.x*792/page.width, y: i.y*612/page.height })).filter(i => i.text);
}
function headerMatch(items: PositionedItem[]) {
  const has = (name: string, x: number, y: number, dy=5) => items.some(i =>
    i.text.toLowerCase() === name.toLowerCase() && Math.abs(i.x-x) < 5 && Math.abs(i.y-y) < dy);
  // The earlier revision moves Market from y=107 to y=115.
  return has("Floorplan",55,126) && has("SQFT",192,126) &&
    has("Status",231,126) && has("Name",269,126) &&
    has("Code",505,126) && has("Rent",594,126) && has("Market",465,111,9);
}
type WorkUnit = {
  unit: string; unitType: string; sqft: number; residentName: string;
  status: string; marketCents: number; rentCents: number; codes: Set<string>;
};
type Plan = { count: number; sqft: number; occupied: number; avgMarketCents: number };

/** Exact plan identity for this layout only; natural sort matches the printed floorplans. */
export function exactOneSiteCategoryLabels(units: ReadonlyArray<{ unitType: string }>): string[] {
  const plans = [...new Set(units.map(u => u.unitType.trim().toUpperCase()))]
    .sort((a,b) => a.localeCompare(b, "en", { numeric: true }));
  const labels = new Map(plans.map((plan,i) => {
    let label = "";
    for (let n = i+1; n > 0; n = Math.floor((n-1)/26)) {
      label = String.fromCharCode(65+(n-1)%26)+label;
    }
    return [plan,label];
  }));
  return units.map(u => labels.get(u.unitType.trim().toUpperCase())!);
}

/** Returns null for other layouts. Once recognized, invalid data must throw, not fall back. */
export function parsePositionedNumericOneSite(pages: PositionedPage[], chargeCodes: ReadonlySet<string>) {
  if (!pages.length) return null;
  const all = pages.map(normalized);
  const first = all[0];
  const brand = col(first.filter(i => i.y >= 24 && i.y <= 46), 0, 220);
  if (!/OneSite\s*Rents\s*v3\./i.test(brand) || !headerMatch(first)) return null;
  if (!rows(first.filter(i => i.y > 133 && i.y < 570)).some(row =>
    unitPattern.test(compact(col(row,0,50))) && planPattern.test(compact(col(row,50,140))))) return null;

  const propertyHeader = first.filter(i => i.y > 25 && i.y < 45 && i.x > 100 && i.x < 700)
    .sort((a,b) => a.x-b.x).map(i => i.text).join(" ").trim();
  const propertyName = propertyHeader.split(/\s+-\s+/).pop()?.trim() ?? "";
  const asOfDate = first.map(i => i.text).join(" ").match(/As of\s+(\d{1,2}\/\d{1,2}\/\d{4})/i)?.[1] ?? "";
  if (!propertyName || !/[A-Za-z]/.test(propertyName) || !asOfDate) fail("property or as-of date is missing");

  const units: WorkUnit[] = [];
  const seen = new Set<string>();
  const plans = new Map<string,Plan>();
  let active: WorkUnit | undefined;
  let inHistory = false, nameCanContinue = false, foundDetailTotals = false;
  let sourceMarket: number | null = null, sourceLease: number | null = null;
  let sourceCount: number | null = null, sourceOccupied: number | null = null, sourceSqft: number | null = null;
  let sourceRent: number | null = null, allLease = 0, allRent = 0, foundRentCode = false;
  let inFloorplanSummary = false, inBillingSummary = false;

  for (const [pageIndex,items] of all.entries()) {
    if (headerMatch(items)) {
      if (foundDetailTotals) fail("detail page follows detail totals");
      for (const row of rows(items.filter(i => i.y > 133 && i.y < 570))) {
        const left = col(row,0,50);
        if (/^totals\s*:/i.test(left)) {
          sourceMarket = cents(col(row,440,490));
          sourceLease = cents(col(row,570,620));
          if (sourceMarket === null || sourceLease === null) fail("detail totals are unreadable");
          foundDetailTotals = true;
          active = undefined;
          break;
        }
        const id = compact(left);
        const type = compact(col(row,50,140));
        const sqft = integer(col(row,185,216));
        const status = col(row,216,266);
        const name = col(row,266,328);
        const market = cents(col(row,440,490));
        const code = compact(col(row,495,570)).toLowerCase();
        const leaseText = col(row,570,620);
        const lease = cents(leaseText);
        const star = leaseText.includes("*");

        if (id || type || sqft !== null) {
          if (!unitPattern.test(id) || !planPattern.test(type) || sqft === null || sqft <= 0 ||
              market === null || !(occupied(status) || vacant(status))) {
            fail(`incomplete or unsupported physical unit row on page ${pageIndex+1}: ${id || "(missing unit)"}`);
          }
          if (seen.has(id)) fail(`duplicate physical unit ${id}`);
          if (occupied(status) && !name) fail(`missing resident name for unit ${id}`);
          active = { unit:id, unitType:type, sqft:sqft!, status,
            residentName:vacant(status) ? "VACANT" : name, marketCents:market!,
            rentCents:0, codes:new Set() };
          units.push(active);
          seen.add(id);
          inHistory = false;
          nameCanContinue = occupied(status);
        } else if (future(status)) {
          inHistory = true;
          nameCanContinue = false;
        } else if (status) {
          fail(`unexpected status without a physical unit on page ${pageIndex+1}: ${status}`);
        } else if (nameCanContinue && active && !code && !leaseText && name) {
          active.residentName += " " + name;
        } else if (code || leaseText) {
          nameCanContinue = false;
        }

        // Retain the active unit across page breaks (a RENT continuation can
        // start the next page). The source explicitly excludes starred
        // future/applicant amounts from its detail totals.
        if (lease !== null && !star) {
          if (lease !== 0 && (!code || !active || inHistory || vacant(active.status))) {
            fail(`unassigned nonzero lease rent on page ${pageIndex+1}`);
          }
          allLease += lease;
          if (code === "rent") {
            foundRentCode = true;
            allRent += lease;
          }
          if (code && chargeCodes.has(code) && active && !inHistory && !vacant(active.status)) {
            active.rentCents += lease;
            active.codes.add(code);
          }
        } else if (code && chargeCodes.has(code) && lease === null && !star && active && !inHistory) {
          fail(`unreadable lease rent for unit ${active.unit}`);
        }
      }
    } else {
      if (!foundDetailTotals) fail(`unrecognized detail page ${pageIndex+1}`);
      const area = items.map(i => i.text).join(" ").match(/Market\s*=\s*([\d,]+)\s*SQFT/i);
      if (area) sourceSqft = Number(area[1].replace(/,/g,""));
      for (const row of rows(items.filter(i => i.y > 85 && i.y < 570))) {
        const plan = compact(col(row,0,145));
        const label = col(row,0,440);
        if (row.some(i => /^Floorplan$/i.test(i.text)) && row.some(i => /^# Units$/i.test(i.text))) {
          inFloorplanSummary = true;
          continue;
        }
        if (/^totals\/averages:/i.test(plan)) {
          sourceCount = integer(col(row,150,215));
          sourceOccupied = integer(col(row,580,630));
          inFloorplanSummary = false;
        } else if (inFloorplanSummary && planPattern.test(plan)) {
          const count = integer(col(row,150,215)), sqft = integer(col(row,220,285));
          const occ = integer(col(row,580,630)), avgMarket = cents(col(row,290,365));
          if (count === null || sqft === null || occ === null || avgMarket === null ||
              count <= 0 || sqft <= 0 || occ > count || plans.has(plan.toUpperCase())) {
            fail(`unreadable or duplicate floorplan summary ${plan}`);
          }
          plans.set(plan.toUpperCase(),{count:count!,sqft:sqft!,occupied:occ!,avgMarketCents:avgMarket!});
        } else if (/^summary billing by transaction code/i.test(label)) {
          inBillingSummary = true;
        } else if (inBillingSummary && /^RENT$/i.test(col(row,0,145))) {
          sourceRent = cents(col(row,240,325));
          if (sourceRent === null) fail("RENT transaction total is unreadable");
        }
      }
    }
  }

  if (!foundDetailTotals || sourceCount === null || sourceOccupied === null || sourceSqft === null ||
      sourceMarket === null || sourceLease === null || !plans.size) fail("required detail or floorplan summary totals are missing");
  const sum = (fn: (u: WorkUnit) => number) => units.reduce((n,u) => n+fn(u),0);
  if (units.length !== sourceCount) fail(`unit count ${units.length}/${sourceCount}`);
  if (sum(u => occupied(u.status) ? 1 : 0) !== sourceOccupied) fail("occupied count differs from source");
  if (sum(u => u.sqft) !== sourceSqft) fail("square footage differs from source");
  if (sum(u => u.marketCents) !== sourceMarket) fail("market rent differs from source");
  if (allLease !== sourceLease) fail(`detail lease rent ${allLease/100}/${sourceLease!/100}`);
  if ((foundRentCode && sourceRent === null) || (sourceRent !== null && allRent !== sourceRent)) {
    fail("RENT transaction amount differs from source");
  }
  if (units.some(u => !plans.has(u.unitType.toUpperCase()))) fail("detail contains a floorplan missing from the summary");
  let count = 0;
  for (const [plan,expected] of plans) {
    const group = units.filter(u => u.unitType.toUpperCase() === plan);
    count += expected.count;
    if (group.length !== expected.count || group.filter(u => occupied(u.status)).length !== expected.occupied ||
        group.some(u => u.sqft !== expected.sqft) ||
        Math.abs(group.reduce((n,u) => n+u.marketCents,0) - expected.avgMarketCents*expected.count) > expected.count/2+0.01) {
      fail(`floorplan ${plan} differs from the printed summary`);
    }
  }
  if (count !== sourceCount) fail("floorplan counts do not sum to physical unit count");
  const warnings = units.filter(u => occupied(u.status) && !u.codes.size)
    .map(u => `Unit ${u.unit} is occupied but has no selected rent charge code.`);
  return { propertyName, asOfDate, pageCount: pages.length, warnings, preserveExactFloorplans: true,
    units: units.map(u => ({unit:u.unit, unitType:u.unitType, sqft:u.sqft,
      residentName:u.residentName, marketRent:u.marketCents/100, chargeCode:[...u.codes].join(", "), rentAmount:u.rentCents/100})) };
}
