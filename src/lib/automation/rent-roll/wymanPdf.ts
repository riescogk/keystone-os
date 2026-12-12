import type { PositionedPage, PositionedItem } from './positionedOneSite';
const fail=(s:string):never=>{throw new Error(`Actual Rent/Utility PDF validation: ${s}. No workbook generated.`)};
const clean=(s:string)=>s.replace(/\s+/g,' ').trim();
const cents=(s:string)=>Math.round(Number(s.replace(/,/g,''))*100);
const money='-?(?:\\d{1,3}(?:,\\d{3})+|\\d+)\\.\\d{2}';
const date='\\d{1,2}/\\d{1,2}/\\d{4}';
export function isActualUtilityPdf(text:string):boolean {
 const t=clean(text);
 return /Properties\s*:/i.test(t)&&/To Date\s*:/i.test(t)&&/To Month\/Year\s*:/i.test(t)&&/Unit\s+Unit Type\s+Unit Sq Ft\s+Name\s+Actual Rent\s+Utility\s+Move In\s*Lease Expiration/i.test(t)&&/Current\s*\/\s*Vacant Residents/i.test(t);
}
function lines(page:PositionedPage):string[]{
 const rows:PositionedItem[][]=[];
 for(const item of page.items.filter(i=>i.text.trim()).sort((a,b)=>a.y-b.y||a.x-b.x)){
  const last=rows[rows.length-1];if(last&&Math.abs(last[0].y-item.y)<=2)last.push(item);else rows.push([item]);
 }
 return rows.map(r=>clean(r.sort((a,b)=>a.x-b.x).map(i=>i.text).join(' ')));
}
export function parseActualUtilityPdf(pages:PositionedPage[]){
 const units:{unit:string;unitType:string;sqft:number;residentName:string;marketRent:null;chargeCode:string;rentAmount:number}[]=[];
 const warnings:string[]=[];let propertyName='',asOfDate='',section='',total:number|null=null,utility=0;
 const key=(s:string)=>s.toLowerCase().replace(/\s+/g,'');
 const row=new RegExp(`^(\\S+)\\s+(\\S+)\\s+(\\d[\\d,]*)(?:\\s+(.+?)\\s+(${money})\\s+(${money})\\s+(${date})\\s+(${date}))?$`);
 const totalPattern=new RegExp(`^(.+?)\\s+(${money})$`);
 const seen=new Set<string>(),areas=new Map<string,number>();
 for(const page of pages)for(const line of lines(page)){
  if(!section){
   if(/^Properties\s*:/i.test(line))propertyName=line.replace(/^Properties\s*:\s*/i,'');
   else if(/^To Date\s*:/i.test(line))asOfDate=line.replace(/^To Date\s*:\s*/i,'');
   else if(/\s*-\s*Current\s*\/\s*Vacant Residents$/i.test(line))section=line.replace(/\s*-\s*Current\s*\/\s*Vacant Residents$/i,'');
   continue;
  }
  if(/^Unit\s+Unit Type\s+Unit Sq Ft\s+Name\s+Actual Rent\s+Utility\s+Move In\s*Lease Expiration$/i.test(line)||/^Page \d+ of \d+$/i.test(line))continue;
  if(total!==null)fail('unexpected content after property total');
  const t=totalPattern.exec(line);if(t&&key(t[1])===key(section)){total=cents(t[2]);continue;}
  const m=row.exec(line);if(!m)fail('unrecognized detail row');
  const [,unit,unitType,area,name,rent,util,moveIn]=m!;
  const sqft=Number(area.replace(/,/g,'')),vacant=!name||/^vacant$/i.test(name);
  if(!/^[\w-]+$/.test(unit)||!/[0-9]/.test(unit)||!Number.isSafeInteger(sqft)||sqft<=0||seen.has(key(unit)))fail(`invalid or duplicate unit ${unit}`);
  if(vacant&&rent&&cents(rent)!==0)fail(`vacant unit ${unit} has nonzero rent`);
  if(!vacant&&(!rent||!util||!Number.isSafeInteger(cents(rent))||!Number.isSafeInteger(cents(util))))fail(`missing or invalid charges for ${unit}`);
  const plan=key(unitType);if(!/^[a-z]*\d+b\d+b$/i.test(unitType))fail(`unsupported floor plan for ${unit}`);
  if(areas.has(plan)&&areas.get(plan)!==sqft)fail(`multiple square footages for floor plan ${unitType}; requires grouping review`);
  areas.set(plan,sqft);seen.add(key(unit));utility+=util?cents(util):0;
  if(moveIn&&new Date(moveIn)>new Date(asOfDate))warnings.push(`Unit ${unit}: listed resident has a move-in date after the report date; retained as shown in Current/Vacant Residents.`);
  units.push({unit,unitType,sqft,residentName:vacant?'VACANT':name,marketRent:null,chargeCode:vacant?'':'rent',rentAmount:vacant?0:cents(rent)/100});
 }
 if(!propertyName||key(propertyName)!==key(section)||!new RegExp(`^${date}$`).test(asOfDate)||total===null||!units.length)fail('missing or inconsistent metadata, detail or total');
 if(units.reduce((a,u)=>a+Math.round(u.rentAmount*100),0)!==total)fail('actual rent differs from printed total');
 warnings.push(`Actual Rent reconciles to printed property total. Utility (${(utility/100).toFixed(2)}) excluded. Market rent not provided. Rent label is generated, not a source charge code. Blank resident/rent rows treated as vacant. No independent unit count is printed.`);
 return {propertyName:propertyName.replace(/\s*\([^)]*\)\s*$/,''),asOfDate,units,warnings,pageCount:pages.length};
}
