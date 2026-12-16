import test from "node:test";
import assert from "node:assert/strict";
import {
  parsePositionedNumericOneSite,
  exactOneSiteCategoryLabels,
} from "../src/lib/automation/rent-roll/positionedNumericOneSite.ts";

// Synthetic fixture, deliberately no actual property or resident information.
const row = (y, columns) => columns.map(([x, text]) => ({ x, y, text }));
const page = (items) => ({ width: 792, height: 612, items });
const brand = [
  ...row(36, [[20, "OneSite Rents v3.0"], [300, "Example Company - Sample Apartments"]]),
  ...row(67, [[371, "As of 01/01/2026"]]),
];
const header = (marketY = 107) => [
  ...brand,
  ...row(marketY, [[465, "Market"]]),
  ...row(126, [[55, "Floorplan"], [192, "SQFT"], [231, "Status"],
    [269, "Name"], [505, "Code"], [594, "Rent"]]),
];
function fixture(marketY = 107) {
  return [
    page([
      ...header(marketY),
      ...row(146, [[19, "101"], [55, "1A"], [195, "980"], [228, "Occupied-NTVL"],
        [269, "Example,"], [460, "1,000.00"], [505, "RENT"], [578, "925.00"]]),
      ...row(155, [[269, "Resident"]]),
      ...row(170, [[228, "Applicant"], [269, "Future Tenant"], [505, "RENT"],
        [578, "1,050.00"], [605, "*"]]),
      ...row(196, [[19, "102"], [55, "1AA"], [195, "980"], [228, "Occupied"],
        [269, "Second Tenant"], [460, "1,100.00"], [505, "CONC/SPECL"], [590, "0.00"]]),
    ]),
    page([
      ...header(marketY),
      // No new unit ID: RENT belongs to 102 on the previous page.
      ...row(146, [[505, "RENT"], [578, "1,025.00"]]),
      ...row(161, [[218, "Pending renewal"], [505, "RENT"], [578, "1,200.00"], [605, "*"]]),
      ...row(183, [[19, "103"], [55, "2G"], [195, "980"], [220, "Vacant-Leased"],
        [269, "VACANT"], [460, "1,200.00"], [590, "0.00"], [605, "*"]]),
      ...row(200, [[228, "Applicant"], [505, "RENT"], [578, "1,200.00"], [605, "*"]]),
      ...row(250, [[20, "totals:"], [458, "3,300.00"], [578, "1,950.00"]]),
    ]),
    page([
      ...brand,
      ...row(97, [[41, "Amt / SQFT: Market = 2,940 SQFT; Leased = 1,960 SQFT;"]]),
      ...row(121, [[41, "Floorplan"], [167, "# Units"]]),
      ...row(134, [[41, "1A"], [178, "1"], [239, "980"], [317, "1,000.00"], [606, "1"]]),
      ...row(146, [[41, "1AA"], [178, "1"], [239, "980"], [317, "1,100.00"], [606, "1"]]),
      ...row(159, [[41, "2G"], [178, "1"], [239, "980"], [317, "1,200.00"], [606, "0"]]),
    ]),
    page([
      ...brand,
      ...row(94, [[174, "3"], [603, "2"], [41, "totals / averages:"]]),
      ...row(294, [[41, "summary billing by transaction code for current date"]]),
      ...row(354, [[41, "RENT"], [265, "1,950.00"]]),
    ]),
  ];
}
const parse = (pages) => parsePositionedNumericOneSite(pages, new Set(["rent"]));

test("numeric units, split rent across pages, starred history, split summary and exact plans", () => {
  const r = parse(fixture());
  assert.ok(r);
  assert.equal(r.asOfDate, "01/01/2026");
  assert.equal(r.propertyName, "Sample Apartments");
  assert.equal(r.pageCount, 4);
  assert.equal(r.preserveExactFloorplans, true);
  assert.deepEqual(r.units.map(u => [u.unit, u.unitType, u.residentName, u.rentAmount, u.chargeCode]), [
    ["101", "1A", "Example, Resident", 925, "rent"],
    ["102", "1AA", "Second Tenant", 1025, "rent"],
    ["103", "2G", "VACANT", 0, ""],
  ]);
  assert.deepEqual(exactOneSiteCategoryLabels(r.units), ["A", "B", "C"]);
  assert.deepEqual(r.warnings, []);
});
test("older header with shifted Market baseline", () => assert.equal(parse(fixture(115)).units.length, 3));
test("other layouts are not routed into numeric parser", () => {
  const pages = fixture();
  for (const p of pages) for (const i of p.items) if (i.text === "Code") i.x = 524;
  assert.equal(parse(pages), null);
  const bedBath = fixture();
  for (const p of bedBath.slice(0,2)) for (const i of p.items) {
    if (i.x === 55 && i.text !== "Floorplan") i.text = "1B1B";
  }
  assert.equal(parse(bedBath), null);
});
test("wrong physical count fails closed", () => {
  const pages = fixture();
  pages[3].items.find(i => i.x === 174).text = "4";
  assert.throws(() => parse(pages), /unit count 3\/4/);
});
test("wrong source RENT amount fails closed", () => {
  const pages = fixture();
  pages[3].items.find(i => i.x === 265).text = "1,951.00";
  assert.throws(() => parse(pages), /RENT transaction amount differs/);
});
test("wrong floorplan mix fails closed", () => {
  const pages = fixture();
  pages[2].items.find(i => i.y === 146 && i.x === 239).text = "981";
  assert.throws(() => parse(pages), /floorplan 1AA differs/);
});
test("duplicate unit ID fails closed", () => {
  const pages = fixture();
  pages[1].items.find(i => i.x === 19 && i.text === "103").text = "102";
  assert.throws(() => parse(pages), /duplicate physical unit/);
});
test("missing summary fails closed", () => assert.throws(() => parse(fixture().slice(0,2)), /required detail or floorplan summary totals are missing/));
test("category mapping uses complete plan identity and supports AA onward", () => {
  const units = Array.from({length: 28}, (_,i) => ({unitType: `${i+1}A`}));
  assert.deepEqual(exactOneSiteCategoryLabels(units).slice(-3), ["Z","AA","AB"]);
  assert.deepEqual(exactOneSiteCategoryLabels([{unitType:"2G"},{unitType:"1C1"},{unitType:"1C"},{unitType:"1CC"}]), ["D","B","A","C"]);
});
