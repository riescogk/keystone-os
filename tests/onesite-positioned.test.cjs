// Run from repo root: node --test tests/onesite-positioned.test.cjs
// Set KEYSTONE_MONARCH_FIXTURE to the original PDF path to run the real pipeline.
const assert=require('node:assert/strict');
const test=require('node:test');
const fs=require('node:fs');
const path=require('node:path');
const Module=require('node:module');
const ts=require('typescript');
require.extensions['.ts']=(mod,file)=>mod._compile(ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,esModuleInterop:true}}).outputText,file);
const resolve=Module._resolveFilename;
Module._resolveFilename=function(request,...args){return resolve.call(this,request.startsWith('@/')?path.resolve(__dirname,'../src',request.slice(2)):request,...args);};
const {parsePositionedOneSite}=require('../src/lib/automation/rent-roll/positionedOneSite.ts');
const page=(items)=>({width:792,height:612,items:items.map(([text,x,y])=>({text,x,y}))});
const detailHeader=[['OneSite Rents v3.0',19,35],['Page 1 of 2',731,35],['Example Company - Example Apartments',309,37],['As of 11/30/2026',371,67],['Floorplan',55,126],['SQFT',192,126],['Status',231,126],['Name',269,126],['Code',524,126],['Rent',594,126],['Market',465,107]];
const data=[...detailHeader,
 ['1-1',19,147],['1B1B',55,147],['745',196,148],['Occupied-NTV',219,148],['Current,',269,147],['1,137.00',459,146],['RENT',527,147],['80.00',588,146],
 ['Resident',269,157],
 ['SUBRENT',527,166],['1,000.00',580,166],
 ['Former',230,180],['RENT',527,180],['900.00',580,180],['*',605,180],
 ['1-2',19,200],['T1B1B',55,200],['745',196,200],['Vacant-Leased',219,200],['VACANT',269,200],['837.00',459,200],['0.00',588,200],['*',605,200],
 ['totals:',19,240],['1,974.00',456,239],['1,080.00',576,239]
];
const summary=[['Amt / SQFT: Market = 1,490 SQFT; Leased = 745 SQFT;',40,97],['occupancy and rents summary for current date',40,259],['1B1B',40,134],['1',173,134],['745',237,134],['1',601,134],['T1B1B',40,146],['1',173,146],['745',237,146],['0',601,146],['totals / averages:',40,210],['2',173,210],['1',601,210]];
const run=(d=data,s=summary,codes=['rent','subrent'])=>parsePositionedOneSite([page(d),page(s)],new Set(codes));
test('coordinates preserve NTV units, floorplans, wrapped names and selected current charges; historical and vacant amounts excluded',()=>{
 const r=run();assert.equal(r.propertyName,'Example Apartments');assert.equal(r.asOfDate,'11/30/2026');assert.equal(r.units.length,2);
 assert.deepEqual(r.units.map(u=>[u.unit,u.unitType,u.residentName,u.marketRent,u.chargeCode,u.rentAmount]),[['1-1','1B1B','Current, Resident',1137,'rent, subrent',1080],['1-2','T1B1B','VACANT',837,'',0]]);
 assert.equal(run(data,summary,['rent']).units[0].rentAmount,80);
});
test('recognized layout fails closed on missing, duplicate, mismatched units and bad totals',()=>{
 assert.throws(()=>run(data.filter(i=>i[2]!==200)),/validation failed/);
 assert.throws(()=>run(data.map(i=>i[0]==='1-2'?['1-1',i[1],i[2]]:i)),/duplicate unit/);
 assert.throws(()=>run(data.map(i=>i[0]==='1,974.00'?['1,975.00',i[1],i[2]]:i)),/market rent/);
 assert.throws(()=>run(data.map(i=>i[0]==='1,080.00'?['1,081.00',i[1],i[2]]:i)),/detail lease rent/);
 assert.throws(()=>run(data,summary.filter(i=>i[0]!=='totals / averages:')),/required detail or floorplan summary/);
 assert.throws(()=>run(data,summary.map(i=>i[0]==='1B1B'?['3B1B',i[1],i[2]]:i)),/floorplan/);
});
test('different format falls through to its existing parser',()=>assert.equal(parsePositionedOneSite([page([['Other format',20,35]])],new Set(['rent'])),null));
test('real Monarch Ridge PDF: production dispatcher, XLSX summary, and AI category rule', {skip:!process.env.KEYSTONE_MONARCH_FIXTURE}, async()=>{
 const filename=process.env.KEYSTONE_MONARCH_FIXTURE;
 const {extractPdfRentRoll}=require('../src/lib/automation/rent-roll/extractPdfRentRoll.ts');
 const {buildPdfRentRollWorkbook}=require('../src/lib/automation/rent-roll/processRentRoll.ts');
 const {deriveRentRollCategoriesFromAI}=require('../src/lib/automation/ai-verification/rentRollPostProcess.ts');
 const ExcelJS=require('exceljs');
 const extracted=await extractPdfRentRoll(fs.readFileSync(filename),['rent','subrent','erent']);
 const {units}=extracted;assert.equal(extracted.propertyName,'Monarch Ridge Apartments');assert.equal(extracted.asOfDate,'11/30/2026');assert.equal(units.length,240);assert.equal(new Set(units.map(u=>u.unit)).size,240);
 assert.equal(units.filter(u=>u.residentName==='VACANT').length,24);assert.equal(units.filter(u=>u.residentName!=='VACANT').length,216);
 const sum=key=>units.reduce((s,u)=>s+Number(u[key]),0);
 assert.equal(sum('sqft'),209400);assert.equal(sum('marketRent'),300594);assert.equal(sum('rentAmount'),260313);
 const expected={'1B1B':18,'2B1B':175,'3B1B':20,'T1B1B':6,'T2B1B':17,'T3B1B':4};
 for(const [p,n] of Object.entries(expected))assert.equal(units.filter(u=>u.unitType===p).length,n);
 for(const [id,plan,rent] of [['10-7','1B1B',1080],['11-4','1B1B',1137],['29-5','2B1B',1273]]){const u=units.find(x=>x.unit===id);assert.ok(u);assert.equal(u.unitType,plan);assert.equal(u.rentAmount,rent);}
 const output=await buildPdfRentRollWorkbook({...extracted,originalFilename:path.basename(filename)});assert.equal(output.unitCount,240);
 const w=new ExcelJS.Workbook();await w.xlsx.load(output.buffer);const clean=w.getWorksheet('Clean Rent Roll');const ss=w.getWorksheet('Summary');assert.equal(clean.rowCount,241);assert.equal(ss.getRow(1).getCell(1).value,'Monarch Ridge Apartments');
 const groups=new Map();clean.eachRow((row,n)=>{if(n>1){const type=row.getCell(2).value;const category=row.getCell(4).value;const old=groups.get(type);if(old)assert.equal(old,category);else groups.set(type,category);}});
 assert.equal(groups.size,6);assert.equal(new Set(groups.values()).size,6);
 const mix=[];ss.eachRow(row=>{if(/^[A-F]$/.test(String(row.getCell(1).value)))mix.push([1,2,3,4,5,6].map(c=>row.getCell(c).value));});
 assert.deepEqual(mix,[['A',745,18,17,1,0],['B',875,175,159,16,0],['C',980,20,19,1,0],['D',745,6,5,1,0],['E',875,17,13,4,0],['F',980,4,3,1,0]]);
 const total=ss.lastRow;assert.deepEqual([3,4,5,6].map(c=>total.getCell(c).value),[240,216,24,0]);
 const ai=deriveRentRollCategoriesFromAI({units});for(const u of ai.units)assert.equal(u.unitCategory,groups.get(u.unitType));
});
