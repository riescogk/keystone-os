const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const ts = require('typescript');
require.extensions['.ts'] = (mod, file) => mod._compile(ts.transpileModule(fs.readFileSync(file,'utf8'), {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,esModuleInterop:true}}).outputText,file);
const {confirmedPartialPeriodLabel} = require('../src/lib/automation/ie/partialPeriod.ts');
const {normalizePeriodLabel} = require('../src/lib/automation/ai-verification/normalize.ts');
const {compareIEDocuments} = require('../src/lib/automation/ai-verification/compare.ts');
const months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ').map(month=>({month,year:'2026'}));
test('Davis ten-month range requires exact consecutive headers',()=>{
 const text='Period = Jan 2026-Oct 2026';
 assert.equal(confirmedPartialPeriodLabel(text,months.slice(0,10)),'Jan 2026–Oct 2026');
 assert.equal(confirmedPartialPeriodLabel(text,months),null);
 assert.equal(confirmedPartialPeriodLabel(text,months.slice(1,11)),null);
 assert.equal(confirmedPartialPeriodLabel('Period = Jan 2026-Dec 2026',months),null);
 assert.equal(confirmedPartialPeriodLabel('Period = Mar 2026-Oct 2026',months.slice(2,10)),'Mar 2026–Oct 2026');
});
test('equivalent exact ranges normalize; T12 and other periods remain distinct',()=>{
 assert.equal(normalizePeriodLabel('Jan–Oct 2026'),normalizePeriodLabel('Jan 2026 - Oct 2026'));
 assert.notEqual(normalizePeriodLabel('Jan–Oct 2026'),normalizePeriodLabel("T12 Oct '26"));
 assert.notEqual(normalizePeriodLabel('Jan–Oct 2026'),normalizePeriodLabel('Feb–Oct 2026'));
 assert.equal(normalizePeriodLabel('2026 Budget'),'2026 budget');
 assert.equal(normalizePeriodLabel("T12 Oct '26"),"t12 oct '26");
});
const doc=(label,value)=>({propertyName:'Example',sources:[],periodLabels:[label],warnings:[],rows:[{accountCode:'4310',internalNumber:null,lineItem:'Rent',isSummary:false,values:{[label]:value}}]});
test('matching values pass; genuine value and period errors remain detectable',()=>{
 const base=doc('Jan 2026–Oct 2026',1693379);
 assert.equal(compareIEDocuments(base,doc('Jan–Oct 2026',1693379)).status,'passed');
 assert.equal(compareIEDocuments(base,doc('Jan–Oct 2026',1693378)).discrepancies.length,1);
 assert.equal(compareIEDocuments(base,doc("T12 Oct '26",1693379)).status,'discrepancies');
});
