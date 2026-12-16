import assert from "node:assert/strict";
import test from "node:test";
import { isQuickBooksCMYTD, parseQuickBooksCMYTD } from "../src/lib/automation/ie/positionedQuickBooksCMYTD.ts";

function page(lines) {
  return { items: lines.flatMap((line,i) => line.map((text,j) => ({text, x: j === 0 ? 50 : 200 + j * 60, y: 50 + i * 12}))) };
}

function fixture(year = 2024, three = true, property = "Example Community, LLC", separator = "·") {
  const yy = String(year).slice(-2);
  const values = (label, annual) => three ? [label, "1.00", "2.00", annual] : [label, annual];
  const header = three ? ["Dec " + yy, "Nov " + yy, "Jan - Dec " + yy] : ["Jan - Dec " + yy];
  return [
    page([
      [property,"2:15 PM"],["Profit & Loss CM & YTD","Jan 12, '25"],["December " + year,"Accrual Basis"],
      header,["Ordinary Income/Expense"],["Income"],
      values("4100 " + separator + "Rental Income","1,500.25"),
      values("4200 " + separator + "Credits","(100.25)"),
      values("Total Income","1,400.00"),values("Gross Profit","1,400.00"),["Expense"],
      ["5100 1 " + separator + "Office"],values("5100 2 " + separator + "Supplies","120.00"),
      ["Page 1 of 2"]
    ]),
    page([
      header,values("5100 1 " + separator + "Office - Other","30.00"),
      values("Total 5100 1 " + separator + "Office","150.00"),
      values("5200 " + separator + "Taxes","250.00"),
      values("Total Expense","400.00"),values("Net Ordinary Income","1,000.00"),
      ["Other Income/Expense"],["Other Expense"],values("6100 " + separator + "Interest","1,025.00"),
      values("Total Other Expense","1,025.00"),values("Net Other Income","(1,025.00)"),
      values("Net Income","(25.00)"),["Page 2 of 2"]
    ]),
  ];
}

test("recognizes only explicit CM & YTD title", () => {
  assert.equal(isQuickBooksCMYTD(["Example Community\nProfit & Loss CM & YTD\nDecember 2024"]),true);
  assert.equal(isQuickBooksCMYTD(["Profit & Loss\nJanuary through December 2024"]),false);
});
test("three columns: annual only, parent subtotal reconciled across pages, negative cents retained", () => {
  const report = parseQuickBooksCMYTD(fixture());
  assert.equal(report.propertyName,"Example Community");
  assert.deepEqual(report.labels,["2024"]);
  assert.equal(report.reportType,"annual");
  assert.equal(report.sourceFormat,"quickbooks-cm-ytd");
  const row = name => report.rows.find(r => r.name === name);
  assert.deepEqual(row("Rental Income").values,[1500.25]);
  assert.deepEqual(row("Credits").values,[-100.25]);
  assert.equal(row("Office - Other").accountCode,"5100 1");
  assert.equal(row("Total Office").accountCode,null);
  assert.deepEqual(row("Total Office").values,[150]);
  assert.deepEqual(row("Net Income").values,[-25]);
  assert.equal(report.rows.length,14);
});
test("one column, alternate account separator, explicit DBA property", () => {
  const report = parseQuickBooksCMYTD(fixture(2023,false,"Operating Company, LLC dba Example Community","ꞏ"));
  assert.equal(report.propertyName,"Example Community");
  assert.deepEqual(report.labels,["2023"]);
  assert.deepEqual(report.rows.find(r => r.accountCode === "4100").values,[1500.25]);
});
test("rejects a missing annual amount instead of taking the prior month", () => {
  const pages=fixture();
  pages[0].items=pages[0].items.filter(i=>i.text!=="1,500.25");
  assert.throws(()=>parseQuickBooksCMYTD(pages),/Unexpected number of amounts/);
});
test("rejects contradictory annual totals", () => {
  const pages=fixture();
  pages[1].items.find(i=>i.text==="(25.00)").text="(26.00)";
  assert.throws(()=>parseQuickBooksCMYTD(pages),/Net Income does not reconcile/);
});
test("rejects a bad grouped subtotal", () => {
  const pages=fixture();
  pages[1].items.find(i=>i.text==="150.00").text="151.00";
  assert.throws(()=>parseQuickBooksCMYTD(pages),/Total 5100 1.*does not reconcile/);
});
test("rejects a mismatched YTD year", () => {
  const pages=fixture();
  pages[1].items.find(i=>i.text==="Jan - Dec 24").text="Jan - Dec 23";
  assert.throws(()=>parseQuickBooksCMYTD(pages),/YTD year mismatch/);
});
test("rejects a missing page even when some financial data is present", () => {
  assert.throws(()=>parseQuickBooksCMYTD(fixture().slice(0,1)),/Page sequence mismatch/);
});
test("rejects non-December periods instead of treating partial actuals as annual", () => {
  const pages=fixture();
  pages[0].items.find(i=>i.text==="December 2024").text="November 2024";
  assert.throws(()=>parseQuickBooksCMYTD(pages),/December full-calendar-year/);
});
