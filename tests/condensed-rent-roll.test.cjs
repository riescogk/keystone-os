// Run: node --test tests/condensed-rent-roll.test.cjs
const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const ts = require('typescript');
const ExcelJS = require('exceljs');
require.extensions['.ts'] = (mod, file) => mod._compile(ts.transpileModule(fs.readFileSync(file,'utf8'), {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,esModuleInterop:true}}).outputText,file);
const {processRentRoll} = require('../src/lib/automation/rent-roll/processRentRoll.ts');
const rows = [['As of 11/01/26'],['Example - Current//Vacant Residents'],['001','A1',500,1200,50,2.4],['002','A1',500,'Vacant'],[null,null,1000,1200,50,1.2]];
async function run(data) { const w = new ExcelJS.Workbook(); w.addWorksheet('Sheet1').addRows(data); return processRentRoll(Buffer.from(await w.xlsx.writeBuffer()),'sample.xlsx',{chargeCodes:['rent','subrent']}); }
async function check(result,count,occupied,vacant,sqft,rent) { const w = new ExcelJS.Workbook(); await w.xlsx.load(result.buffer); const clean=w.getWorksheet('Clean Rent Roll'); assert.equal(result.unitCount,count); assert.equal(clean.rowCount,count+1); let area=0, amount=0; clean.eachRow((r,n)=>{if(n>1){area+=r.getCell(3).value;amount+=r.getCell(8).value;assert.equal(r.getCell(6).value,null);assert.ok(!r.getCell(7).value);}}); assert.equal(area,sqft); assert.equal(amount,rent); const summary=w.getWorksheet('Summary'); const total=summary.lastRow; assert.deepEqual([3,4,5,6].map(c=>total.getCell(c).value),[count,occupied,vacant,0]); assert.ok(w.getWorksheet('Original Rent Roll')); }
test('condensed workbook output and totals',async()=>{const r=await run(rows);await check(r,2,1,1,1000,1200);assert.ok(r.warnings.some(w=>w.includes('column E')));});
test('reject duplicates, missing totals, inconsistent totals, extra columns',async()=>{await assert.rejects(run([...rows.slice(0,3),rows[2],...rows.slice(3)]),/duplicate/);await assert.rejects(run(rows.slice(0,-1)),/totals row missing/);await assert.rejects(run([...rows.slice(0,-1),[null,null,1000,1201,50]]),/validation failed/);await assert.rejects(run([...rows.slice(0,2),[...rows[2],'unexpected'],...rows.slice(3)]),/unexpected columns/);});
test('legacy charge-code path remains active',async()=>{const r=await run([['Current/Notice/Vacant Residents'],['001','A1',500,null,'Resident',1400,'rent',1200],['002','A1',500,null,'VACANT',1400]]);const w=new ExcelJS.Workbook();await w.xlsx.load(r.buffer);assert.equal(r.unitCount,2);assert.equal(w.getWorksheet('Clean Rent Roll').getRow(2).getCell(8).value,1200);});
test('actual Davis workbook', {skip:!process.env.KEYSTONE_DAVIS_FIXTURE},async()=>{await check(await processRentRoll(fs.readFileSync(process.env.KEYSTONE_DAVIS_FIXTURE),'Davis.xlsx',{chargeCodes:['rent','erent','subrent']}),102,98,4,54760,188319);});
