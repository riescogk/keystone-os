import type { PositionedPage, PositionedItem } from './positionedOneSite';

type Unit = { unit:string; unitType:string; unitCategory?:string|null; sqft:number; residentName:string; marketRent:number|null; chargeCode:string; rentAmount:number };
const fail=(s:string):never=>{throw new Error(`Rent roll PDF validation: ${s}. No workbook generated.`)};
const clean=(s:string)=>s.replace(/\s+/g,' ').trim();
const num=(s:string)=>Number(s.replace(/,/g,''));
const money='[\\d,]+\\.\\d{2}';
function rows(page:PositionedPage,w:number,h:number) {
 const items=page.items.map(i=>({...i,x:i.x*w/page.width,y:i.y*h/page.height})).filter(i=>i.text.trim()).sort((a,b)=>a.y-b.y||a.x-b.x);
 const out:PositionedItem[][]=[];
 for(const i of items){const last=out[out.length-1];if(last&&i.y-last[0].y<=2)last.push(i);else out.push([i]);}
 return out;
}
const col=(r:PositionedItem[],lo=0,hi=10000)=>clean(r.filter(i=>i.x>=lo&&i.x<hi).sort((a,b)=>a.x-b.x).map(i=>i.text).join(' '));
const sum=(u:Unit[],k:'sqft'|'marketRent'|'rentAmount')=>u.reduce((a,b)=>a+(b[k]??0),0);
const eq=(a:number,b:number)=>Math.abs(a-b)<0.005;
function unique(units:Unit[]) {if(!units.length||new Set(units.map(u=>u.unit.toLowerCase())).size!==units.length)fail('empty or duplicate physical units');}
export function additionalPdfKind(text:string) {
 const t=clean(text).toLowerCase();
 if(t.includes('unit letter')&&t.includes('sq ft (inferred)')&&t.includes('rent (inferred)')&&t.includes('other amount (unlabeled)'))return 'corrected';
 if(t.includes('include advertised rent')&&t.includes('include non-revenue units')&&t.includes('bd/ba')&&t.includes('market rent')&&t.includes('lease from')&&t.includes('lease to'))return 'advertised';
 return null;
}
export function parseAdditionalPdf(pages:PositionedPage[],kind:'corrected'|'advertised') {
 const units:Unit[]=[]; const warnings:string[]=[];
 if(kind==='corrected'){
  const planToLetter=new Map<string,string>(),letterToPlan=new Map<string,string>();
  const re=new RegExp(`^(\\d+)\\s+(\\S+)\\s+([A-Za-z]+)\\s+([\\d,]+)\\s+(?:(${money})\\s+(${money})\\s+(${money})\\s+Occupied\\s*\\(inferred\\)|(Vacant))$`,'i');
  for(const page of pages)for(const row of rows(page,612,792)){
   const line=col(row);if(/^Unit\s+Unit Type\s+Unit Letter/i.test(line))continue;
   const m=re.exec(line);if(!m)fail(`unrecognized corrected-table row: ${line.slice(0,50)}`);
   const [,unit,unitType,letter,area,rent,,ratio,vacant]=m!;const sqft=num(area);const rentAmount=vacant?0:num(rent);
   if(sqft<=0||!Number.isFinite(rentAmount)||(!vacant&&Math.abs(rentAmount/sqft-num(ratio))>0.0051))fail(`invalid area or rent/SQFT for unit ${unit}`);
   const key=unitType.toLowerCase()+'|'+sqft,l=letter.toUpperCase();
   if((planToLetter.has(key)&&planToLetter.get(key)!==l)||(letterToPlan.has(l)&&letterToPlan.get(l)!==key))fail('inconsistent unit letters');
   planToLetter.set(key,l);letterToPlan.set(l,key);
   units.push({unit,unitType,unitCategory:l,sqft,residentName:vacant?'VACANT':'',marketRent:null,chargeCode:'',rentAmount});
  }
  unique(units);warnings.push('Corrected table: rent, area and occupied status are inferred in the source. Market rent, resident names, transaction codes, property name and as-of date are not supplied. Unlabeled other amount is excluded. No independent source totals are printed; all visible rows were parsed and rent/SQFT checked.');
  return {propertyName:'',asOfDate:'',units,warnings,pageCount:pages.length};
 }
 let propertyName='',asOfDate='';let totals:{count:number;occupancy:number;sqft:number;market:number;rent:number}|undefined;let grand:{count:number;occupancy:number;market:number;rent:number}|undefined;
 for(const page of pages)for(const row of rows(page,792,612)){
  const line=col(row),left=col(row,0,190),status=col(row,355,450);
  if(/^Properties:/i.test(line)){propertyName=line.replace(/^Properties:\s*/i,'');continue;}
  if(/^As of:/i.test(line)){asOfDate=line.replace(/^As of:\s*/i,'');continue;}
  const t=/^(Total\s+)?(\d+)\s+Units$/i.exec(left);
  if(t){const occ=/^([\d.]+)%\s+Occupied$/i.exec(status);const market=col(row,515,565),rent=col(row,565,620),sq=col(row,450,515);if(!occ||!market||!rent)fail('unreadable totals');const val={count:num(t[2]),occupancy:num(occ![1]),market:num(market),rent:num(rent)};if(t[1]){if(grand)fail('multiple grand totals');grand=val;}else{if(totals||!sq)fail('multiple or incomplete property totals');totals={...val,sqft:num(sq)};}continue;}
  const type=col(row,190,230),tenant=col(row,230,355);
  if(!/^\d+\/\d+(?:\.\d+)?$/.test(type)&&!/^(Current|Vacant-Unrented|Vacant-Rented)$/i.test(status)){
   if(/#\d+/.test(left))fail(`unrecognized detail row ${left}`);continue;
  }
  if(totals||grand)fail('detail after totals');
  const sq=col(row,450,515),market=col(row,515,565),rent=col(row,565,620),vacant=/^Vacant-(?:Unrented|Rented)$/i.test(status);
  if(!left||!/^\d+\/\d+(?:\.\d+)?$/.test(type)||!/^\d[\d,]*$/.test(sq)||num(sq)<=0||(!vacant&&(!/^Current$/i.test(status)||!tenant||!rent))||(vacant&&(tenant||rent)))fail(`incomplete or unsupported row ${left}`);
  if([market,rent].some(x=>x&&!new RegExp(`^${money}$`).test(x)))fail(`invalid money for ${left}`);
  units.push({unit:left,unitType:type,sqft:num(sq),residentName:vacant?'VACANT':tenant,marketRent:market?num(market):null,chargeCode:vacant?'':'rent',rentAmount:vacant?0:num(rent)});
 }
 unique(units);if(!totals||!grand||!propertyName||!/^\d{1,2}\/\d{1,2}\/\d{4}$/.test(asOfDate))fail('missing metadata or source totals');
 const occ=units.filter(u=>u.residentName!=='VACANT').length/units.length*100;
 for(const t of [totals!,grand!])if(t.count!==units.length||Math.abs(t.occupancy-occ)>0.051||!eq(t.market,sum(units,'marketRent'))||!eq(t.rent,sum(units,'rentAmount')))fail('unit count, occupancy or financial totals differ from printed source');
 if(totals!.sqft!==sum(units,'sqft'))fail('square footage differs from printed source');
 const missing=units.filter(u=>u.marketRent===null);if(missing.length)warnings.push(`Market rent not reported for ${missing.map(u=>u.unit).join(', ')}; left blank. Printed totals reconcile.`);
 warnings.push('Rent is taken directly from the Rent column; rent is a generated label, not a source transaction code. Categories distinguish BD/BA and square footage.');
 return {propertyName,asOfDate,units,warnings,pageCount:pages.length};
}
