// Run from the Keystone project root: node --test tests/yardi-standard.test.cjs
// Optional real-PDF integration: set KEYSTONE_YARDI_FIXTURE_DIR to a directory
// containing the original three Prairie Brook PDFs. No client data in this ZIP.
const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');
const root = path.resolve(__dirname, '..');
const resolve = Module._resolveFilename;
Module._resolveFilename = function (request, ...args) {
  return resolve.call(this, request.startsWith('@/') ? path.join(root,'src',request.slice(2)) : request, ...args);
};
require.extensions['.ts'] = (mod, file) => {
  const compiled = ts.transpileModule(fs.readFileSync(file,'utf8'), {compilerOptions:{module:ts.ModuleKind.CommonJS, target:ts.ScriptTarget.ES2020, esModuleInterop:true}});
  mod._compile(compiled.outputText,file);
};
const {isYardiStandardRentRoll, parseYardiStandardRentRoll, isYardiStandardIE, parseYardiStandardIE} = require('../src/lib/automation/yardiStandardPdf.ts');
const rr = [`Rent Roll Page 1
Property = Example Homes
As Of = 01/01/2026
Unit Unit Tenant Name Actual Actual Rent Subsidy Tenant Other Misc Misc Move In Lease Move Out Balance
SqFt Rent per Sqft Deposit Deposit per Sqft Expiration
Current/Notice/Vacant Tenants
001-A 1,103.00 Example Person 1,200.00 1.09 300.00 500.00 0.00 0.00 0.00 01/01/2025 12/31/2025 01/15/2026 0.00
001-B 903.00 VACANT 0.00 0.00 0.00 0.00 0.00 0.00 0.00 0.00`, `Rent Roll Page 2
001-C 903.00 Example Person Two 900.00 1.00 0.00 200.00 0.00 0.00 0.00 02/01/2025 02/01/2026 -10.00
Future Tenants/Applicants
001-B 903.00 Future Person 0.00 0.00 0.00 0.00 0.00 0.00 0.00 01/02/2026 01/01/2027 0.00
Total Example Homes 2,100.00 0.72 300.00 700.00 0.00 0.00 0.00 -10.00
Summary Groups Square Actual Subsidy Security Other Misc # Of % Unit % Sqft Balance
Current/Notice/Vacant Tenants 2,909.00 2,100.00 300.00 700.00 0.00 0.00 3 66.67 68.96 -10.00
Future Tenants/Applicants 903.00 0.00 0.00 0.00 0.00 0.00 1 0.00 0.00 0.00`];
const ie = [`Income Statement Page 1
Example Homes
Period = Jan 2025-Dec 2025
Book = Accrual ; Tree = YSI Standard Income Statement
ACCOUNT PERIOD TO DATE % YEAR TO DATE %
INCOME
Rent - Residential 100.00 100.00 1,000.00 100.00
Bad Debt Expense 5.00 1.00 50.00 5.00
TOTAL INCOME 95.00 100.00 950.00 100.00
EXPENSES`, `Income Statement Page 2
Electricity 10.00 10.00 100.00 10.00
Recoverable Utilities (1.00) -1.00 (10.00) -1.00
TOTAL EXPENSES 9.00 9.00 90.00 9.00
NET INCOME 86.00 91.00 860.00 91.00`];
test('standard RR: physical units, sqft labels, subsidy separate, blank market rent and future exclusion',()=>{
  assert.ok(isYardiStandardRentRoll(rr)); const r=parseYardiStandardRentRoll(rr);
  assert.equal(r.units.length,3); assert.equal(r.yardiDetails.length,4);
  assert.deepEqual(r.units.map(x=>x.unitType),['B','A','A']);
  assert.equal(r.units[0].unit,'001-A'); assert.equal(r.units[0].rentAmount,1200);
  assert.equal(r.units[0].marketRent,null); assert.equal(r.yardiDetails[0].subsidy,300);
  assert.equal(r.yardiDetails[0].moveOut,'01/15/2026'); assert.equal(r.units[1].residentName,'VACANT');
});
test('standard RR fails closed for missing or duplicate units',()=>{
  assert.throws(()=>parseYardiStandardRentRoll([rr[0].replace(/^001-B .*$/m,''),rr[1]]),/validation failed/);
  assert.throws(()=>parseYardiStandardRentRoll([rr[0]+'\n'+rr[0].split('\n').find(l=>l.startsWith('001-A ')),rr[1]]),/duplicate/);
});
test('YSI extracts YTD, preserves signs and warns on original discrepancy',()=>{
  assert.ok(isYardiStandardIE(ie)); const r=parseYardiStandardIE(ie);
  assert.deepEqual(r.labels,['2025']); assert.equal(r.rows[0].values[0],1000);
  assert.equal(r.rows.find(x=>x.name==='Bad Debt Expense').values[0],50);
  assert.equal(r.rows.find(x=>x.name==='Recoverable Utilities').values[0],-10);
  assert.ok(r.warnings.some(x=>x.includes('$100.00')&&x.includes('Bad Debt Expense')));
  assert.equal(r.rows.at(-1).values[0],860);
});
test('YSI rejects partial calendar periods and missing totals; legacy signatures are not intercepted',()=>{
  assert.throws(()=>parseYardiStandardIE([ie[0].replace('Dec 2025','Nov 2025'),ie[1]]),/full Jan/);
  assert.throws(()=>parseYardiStandardIE([ie[0],ie[1].replace(/^NET INCOME.*$/m,'')]),/total missing/);
  assert.equal(isYardiStandardRentRoll(['Rent Roll with Lease Charges Current/Notice/Vacant Residents']),false);
  assert.equal(isYardiStandardRentRoll(['OneSite Rents Rent Roll Detail']),false);
  assert.equal(isYardiStandardIE(['Profit & Loss Jan-Dec 2025']),false);
});
const fixtureDir=process.env.KEYSTONE_YARDI_FIXTURE_DIR;
test('real PDFs through Keystone PDF extraction and Excel output', {skip:!fixtureDir}, async()=>{
  const {extractPdfRentRoll}=require('../src/lib/automation/rent-roll/extractPdfRentRoll.ts');
  const {buildPdfRentRollWorkbook}=require('../src/lib/automation/rent-roll/processRentRoll.ts');
  const {processIE}=require('../src/lib/automation/ie/processIE.ts');
  const ExcelJS=require('exceljs');
  const read=name=>fs.readFileSync(path.join(fixtureDir,name));
  const rrName='1-1-26 Prairie Brook Townhomes RR.pdf';
  const parsed=await extractPdfRentRoll(read(rrName),['rent']);
  assert.equal(parsed.units.length,76);
  assert.equal(parsed.yardiDetails.length,78);
  assert.equal(Math.round(parsed.units.reduce((s,x)=>s+x.rentAmount,0)*100),7243192);
  assert.equal(parsed.units.filter(x=>x.unitType==='A').length,39);
  assert.equal(parsed.units.filter(x=>x.unitType==='B').length,37);
  const rrResult=await buildPdfRentRollWorkbook({...parsed,originalFilename:rrName});
  const rrWorkbook=new ExcelJS.Workbook(); await rrWorkbook.xlsx.load(rrResult.buffer);
  const clean=rrWorkbook.getWorksheet('Clean Rent Roll');
  assert.equal(clean.rowCount,77);
  assert.equal(clean.getRow(2).getCell(2).value,'B');
  assert.equal(clean.getRow(2).getCell(4).value,'B');
  assert.ok(rrWorkbook.getWorksheet('Original Source').rowCount>78);
  const files=[2024,2025].map(y=>{const name=`${y} Prairie Brook Townhomes I&E.pdf`;return {name,buffer:read(name)}});
  const ieResult=await processIE(files); assert.equal(ieResult.includedFileNames.length,2);
  assert.ok(ieResult.warnings.some(w=>w.includes('11610.00')));
  const wb=new ExcelJS.Workbook(); await wb.xlsx.load(ieResult.buffer);
  const sheet=wb.getWorksheet('Combined I&E'); const rows=[];
  sheet.eachRow(row=>{if(row.getCell(3).value) rows.push([row.getCell(3).value,row.getCell(4).value,row.getCell(5).value]);});
  assert.deepEqual(rows.find(x=>x[0]==='TOTAL INCOME'),['TOTAL INCOME',601517.64,909589.98]);
  assert.deepEqual(rows.find(x=>x[0]==='TOTAL EXPENSES'),['TOTAL EXPENSES',579763.78,683395.32]);
  assert.deepEqual(rows.find(x=>x[0]==='NET INCOME'),['NET INCOME',21753.86,226194.66]);
  assert.deepEqual(rows.find(x=>x[0]==='Bad Debt Expense'),['Bad Debt Expense',null,5805]);
  assert.equal(rows.at(-1)[0],'NET INCOME'); assert.ok(wb.getWorksheet('Source Warnings'));
});
