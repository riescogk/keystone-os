export type DirectCell = string | number | boolean | Date | null | undefined;
const norm = (v: DirectCell) => String(v ?? '').trim().replace(/\s+/g,' ').toLowerCase();
const required = ['unit','unit type','unit sq ft','actual rent','utilities','pest','move in','lease expiration'];
export function directRentHeader(rows: DirectCell[][]) {
  for(let i=0;i<Math.min(20,rows.length);i++) {
    const names=rows[i].map(norm);
    if(required.every(h=>names.filter(n=>n===h).length===1) && names.filter(Boolean).length===required.length) {
      if(norm(rows[i+1]?.find(v=>norm(v))) .endsWith('current/notice/vacant residents')) return {index:i,columns:required.map(h=>names.indexOf(h))};
    }
  }
  return null;
}
function number(v:DirectCell) { if(typeof v==='number' && Number.isFinite(v)) return v; if(typeof v==='string' && /^-?\d[\d,]*(?:\.\d+)?$/.test(v.trim())) return Number(v.replace(/,/g,'')); return null; }
export function parseDirectRentRows(rows:DirectCell[][]) {
  const header=directRentHeader(rows); if(!header) return null;
  const units=[]; const seen=new Set<string>();
  for(let i=header.index+2;i<rows.length;i++) {
    const row=rows[i]; if(!row.some(v=>norm(v))) continue;
    const [u,t,s,r,utility,pest,move,expiry]=header.columns.map(c=>row[c]);
    const unit=String(u??'').trim(),unitType=String(t??'').trim(),sqft=number(s),rent=number(r);
    if(!unit || !/^[a-z0-9][a-z0-9 -]*$/i.test(unit) || !unitType || sqft===null || sqft<=0 || seen.has(unit.toLowerCase()) || row.some((v,c)=>norm(v)&&!header.columns.includes(c))) throw Error(`Direct rent Excel: invalid or duplicate unit at row ${i+1}.`);
    const vacant=!norm(r)&&![utility,pest,move,expiry].some(v=>norm(v));
    if(!vacant && (rent===null || rent<0 || !norm(move)||!norm(expiry))) throw Error(`Direct rent Excel: ambiguous rent or occupancy at row ${i+1}.`);
    for(const v of [utility,pest]) if(norm(v)&&number(v)===null) throw Error(`Direct rent Excel: invalid additional charge at row ${i+1}.`);
    seen.add(unit.toLowerCase()); units.push({unit,unitType,sqft,unitCategory:'',residentName:vacant?'VACANT':'',marketRent:null,chargeCode:'',rentAmount:vacant?0:rent!});
  }
  if(!units.length) throw Error('Direct rent Excel: no units found.');
  return {units,warnings:['Direct rent Excel: Actual Rent only; utilities and pest excluded. Occupancy inferred from rent and lease fields; resident names, market rent and charge codes unavailable. No independent source totals supplied.']};
}
