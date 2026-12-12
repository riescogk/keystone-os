/** OneSite landscape detail/summary layout with explicit bed/bath floorplan codes.
 * Coordinates are used because PDF content-stream order is not column order.
 * Keep the existing parser for other OneSite layouts. No property-specific data.
 */
export type PositionedItem = { text: string; x: number; y: number };
export type PositionedPage = { width: number; height: number; items: PositionedItem[] };
type Unit = { unit: string; unitType: string; sqft: number; residentName: string; marketRent: number; chargeCode: string; rentAmount: number };
type WorkUnit = Unit & { status: string; codes: Set<string> };
type Floorplan = { count: number; sqft: number; occupied: number };
const planPattern = /^[A-Za-z]*\d+B\d+B$/i;
const occupied = (s: string) => /^Occupied(?:-NTV(?:-Leased)?)?$/i.test(s);
const vacant = (s: string) => /^Vacant(?:-Leased)?$/i.test(s);
const currentStatus = (s: string) => occupied(s) || vacant(s) || /^(?:Admin\s*\/\s*Down|Down|Model)$/i.test(s);
const history = (s: string) => /^(?:Former|Applicant)$/i.test(s);
const fail = (message: string): never => { throw new Error(`OneSite positioned rent roll validation failed: ${message}. No workbook was generated.`); };
const col = (row: PositionedItem[], lo: number, hi: number) => row.filter(i => i.x >= lo && i.x < hi).sort((a,b) => a.x-b.x).map(i=>i.text).join(' ').trim();
const compact = (s: string) => s.replace(/\s+/g,'');
function amount(s: string): number | null {
  const t = compact(s).replace(/[$,*]/g,'');
  if (!/^(?:-?\d+(?:\.\d{2})?|\(\d+(?:\.\d{2})?\))$/.test(t)) return null;
  return Number(t.replace(/^\((.*)\)$/,'-$1'));
}
function integer(s: string): number | null {
  const t = compact(s).replace(/,/g,'');
  return /^\d+$/.test(t) ? Number(t) : null;
}
function close(a: number,b: number) { return Math.abs(a-b) < 0.011; }
function rows(items: PositionedItem[]): PositionedItem[][] {
  const result: PositionedItem[][] = [];
  for (const item of [...items].sort((a,b)=>a.y-b.y || a.x-b.x)) {
    const previous = result[result.length-1];
    // Column baselines on this template differ by up to about two points.
    if (previous && item.y-previous[0].y <= 3.2) previous.push(item);
    else result.push([item]);
  }
  return result;
}
function normalized(page: PositionedPage): PositionedItem[] {
  return page.items.map(i=>({text:i.text.trim(),x:i.x*792/page.width,y:i.y*612/page.height})).filter(i=>i.text);
}
function headerMatch(items: PositionedItem[]) {
  const has = (name: string,x: number,y: number) => items.some(i=>i.text.toLowerCase()===name.toLowerCase() && Math.abs(i.x-x)<5 && Math.abs(i.y-y)<5);
  return has('Floorplan',55,126) && has('SQFT',192,126) && has('Status',231,126) && has('Name',269,126) && has('Code',524,126) && has('Rent',594,126) && has('Market',465,107);
}
/** Return null ONLY for a different layout; never fall back after a recognized layout fails validation. */
export function parsePositionedOneSite(pages: PositionedPage[], chargeCodes: ReadonlySet<string>) {
  if (!pages.length) return null;
  const all = pages.map(normalized);
  const first = all[0];
  const brand=col(first.filter(i=>i.y>=24 && i.y<=46),0,220);
  if (!/OneSite\s*Rents\s*v3\./i.test(brand)) return null;
  // Narrow routing: preserve other existing layouts and floorplan naming schemes.
  const hasBedBathRows=rows(first.filter(i=>i.y>132 && i.y<570)).some(row=>planPattern.test(compact(col(row,50,140))));
  if (!hasBedBathRows) return null;
  if (!headerMatch(first)) {
    // A nearly matching layout with missing column anchors is unsafe to parse.
    const nearMatch=first.filter(i=>i.y>95 && i.y<132 && /^(?:Floorplan|SQFT|Status|Name|Code|Rent|Market)$/i.test(i.text)).length>=5;
    if (nearMatch) fail('bed/bath detail header does not match the supported column positions');
    return null;
  }
  const propertyHeader = first.filter(i=>i.y>25 && i.y<45 && i.x>100 && i.x<700 && !/^Page\s+\d+/i.test(i.text)).sort((a,b)=>a.x-b.x).map(i=>i.text).join(' ').trim();
  const propertyName = propertyHeader.split(/\s+-\s+/).pop()?.trim() ?? '';
  const asOfDate = first.map(i=>i.text).join(' ').match(/As of\s+(\d{1,2}\/\d{1,2}\/\d{4})/i)?.[1] ?? '';
  if (!propertyName || !/[A-Za-z]/.test(propertyName) || !asOfDate) fail('property or as-of date is missing');
  const units: WorkUnit[] = [];
  const seen = new Set<string>();
  const plans = new Map<string,Floorplan>();
  let sourceCount: number|null=null, sourceOccupied: number|null=null, sourceSqft: number|null=null;
  let sourceMarket: number|null=null, sourceLease: number|null=null;
  let allLease=0;
  let active: WorkUnit|undefined;
  let nameCanContinue=false;
  let inHistory=false;
  let foundDetailTotals=false;
  for (const [pageIndex,items] of all.entries()) {
    if (headerMatch(items)) {
      if (foundDetailTotals) fail(`detail page follows detail totals (page ${pageIndex+1})`);
      for (const row of rows(items.filter(i=>i.y>133 && i.y<570))) {
        const left=col(row,0,50);
        if (/^totals\s*:/i.test(left)) {
          sourceMarket=amount(col(row,440,490));
          sourceLease=amount(col(row,575,620));
          if (sourceMarket===null || sourceLease===null) fail('detail totals are unreadable');
          foundDetailTotals=true;
          active=undefined;
          break;
        }
        const id=compact(left);
        const type=compact(col(row,50,140));
        const status=compact(col(row,216,266));
        const name=col(row,266,328);
        const sqft=integer(col(row,185,216));
        const market=amount(col(row,440,490));
        const code=compact(col(row,520,575)).toLowerCase();
        const leaseText=col(row,575,620);
        const lease=amount(leaseText);
        const isUnit = currentStatus(status) && (!!id || !!type || sqft!==null);
        if (isUnit) {
          if (!/^[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)*$/.test(id) || !planPattern.test(type) || sqft===null || sqft<=0 || market===null) fail(`incomplete physical row on page ${pageIndex+1}: ${id || '(missing unit)'}`);
          if (seen.has(id.toLowerCase())) fail(`duplicate unit ${id}`);
          if (occupied(status) && !name) fail(`missing resident name for unit ${id}`);
          const residentName = vacant(status) ? 'VACANT' : /^(?:Admin\/Down|Down)$/i.test(status) ? 'DOWN' : /^Model$/i.test(status) ? 'MODEL' : name;
          active={unit:id,unitType:type,sqft:sqft!,residentName,marketRent:market!,chargeCode:'',rentAmount:0,status,codes:new Set()};
          units.push(active); seen.add(id.toLowerCase()); inHistory=false;
          nameCanContinue=occupied(status);
        } else if (history(status)) {
          inHistory=true; nameCanContinue=false;
        } else if (status && currentStatus(status)) {
          fail(`current status without a complete unit row on page ${pageIndex+1}`);
        } else if (id && /^[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)+$/.test(id) && type && sqft!==null) {
          fail(`unrecognized unit status for ${id}`);
        } else if (nameCanContinue && active && !inHistory) {
          // A wrapped current name can occupy one extra row, before charge continuations.
          if (name && !code && !leaseText && !status) active.residentName += ` ${name}`;
          nameCanContinue=false;
        }
        // The source footer explicitly excludes starred amounts from its detail totals.
        if (lease!==null && !leaseText.includes('*')) {
          if (lease!==0 && !code) fail(`nonzero lease rent without a transaction code on page ${pageIndex+1}`);
          allLease+=lease;
          if (code && chargeCodes.has(code) && !inHistory && active && !vacant(active.status)) {
            active.rentAmount+=lease; active.codes.add(code);
          } else if (code && chargeCodes.has(code) && lease!==0 && (!active || inHistory || vacant(active.status))) {
            fail(`unassigned current rent charge on page ${pageIndex+1}`);
          }
        } else if (code && chargeCodes.has(code) && lease===null && !inHistory && active) {
          fail(`unreadable lease rent for unit ${active.unit}`);
        }
      }
    } else {
      // Read the printed floorplan table; use occupied count rather than "available" (which excludes leased vacancies).
      if (!items.some(i=>/occupancy and rents summary for current date/i.test(i.text))) continue;
      for (const row of rows(items.filter(i=>i.y>125 && i.y<260))) {
        const plan=compact(col(row,0,145));
        if (planPattern.test(plan)) {
          const count=integer(col(row,150,215)), sqft=integer(col(row,220,285)), occ=integer(col(row,580,630));
          if (count===null || sqft===null || occ===null || plans.has(plan.toUpperCase())) fail(`unreadable or duplicate floorplan summary ${plan}`);
          plans.set(plan.toUpperCase(),{count:count!,sqft:sqft!,occupied:occ!});
        } else if (/^totals\/averages:/i.test(plan)) {
          sourceCount=integer(col(row,150,215));
          sourceOccupied=integer(col(row,580,630));
        }
      }
      const area=items.map(i=>i.text).join(' ').match(/Market\s*=\s*([\d,]+)\s*SQFT/i);
      if (area) sourceSqft=Number(area[1].replace(/,/g,''));
    }
  }
  if (!foundDetailTotals || sourceCount===null || sourceOccupied===null || sourceSqft===null || !plans.size || sourceMarket===null || sourceLease===null) fail('required detail or floorplan summary totals are missing');
  const sum=(fn:(u:WorkUnit)=>number)=>units.reduce((n,u)=>n+fn(u),0);
  if (units.length!==sourceCount) fail(`unit count ${units.length}/${sourceCount}`);
  if (sum(u=>occupied(u.status)?1:0)!==sourceOccupied) fail('occupied count differs from source');
  if (sum(u=>u.sqft)!==sourceSqft) fail('square footage differs from source');
  if (!close(sum(u=>u.marketRent),sourceMarket!)) fail(`market rent ${sum(u=>u.marketRent)}/${sourceMarket}`);
  if (!close(allLease,sourceLease!)) fail(`detail lease rent ${allLease}/${sourceLease}`);
  if (units.some(u=>!plans.has(u.unitType.toUpperCase()))) fail('detail contains a floorplan missing from the summary');
  let planCount=0;
  for (const [plan,expected] of plans) {
    const group=units.filter(u=>u.unitType.toUpperCase()===plan);
    planCount+=expected.count;
    if (group.length!==expected.count || group.filter(u=>occupied(u.status)).length!==expected.occupied || group.some(u=>u.sqft!==expected.sqft)) fail(`floorplan ${plan} differs from printed summary`);
  }
  if (planCount!==sourceCount) fail('floorplan counts do not sum to physical unit count');
  const warnings=units.filter(u=>occupied(u.status)&&!u.codes.size).map(u=>`Unit ${u.unit} is occupied but has no selected rent charge code.`);
  return {propertyName,asOfDate,pageCount:pages.length,warnings,units:units.map(({status,codes,...u})=>({...u,chargeCode:[...codes].join(', '),rentAmount:Math.round(u.rentAmount*100)/100}))};
}
