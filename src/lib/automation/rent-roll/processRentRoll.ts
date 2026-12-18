import ExcelJS from "exceljs";
import { condensedCategoryLabels } from "./condensedCategories";
import { exactOneSiteCategoryLabels } from "./positionedNumericOneSite";
import { directRentHeader, parseDirectRentRows, type DirectCell } from "./directRentExcel";
import { genericRentHeader, parseGenericRentRows } from "./genericRentExcel";
import type { YardiRentDetail } from "../yardiStandardPdf";

export interface ProcessRentRollOptions {
  chargeCodes: string[];
}

export interface ProcessRentRollResult {
  buffer: Buffer;
  outputFilename: string;
  warnings: string[];
  unitCount: number;
}

export interface RentRollUnit {
  unit: string;
  unitType: string;
  sqft: number | string | null;
  unitCategory: string;
  residentName: string;
  occupancy?: "occupied" | "vacant" | "model";
  marketRent: number | null;
  chargeCode: string;
  rentAmount: number;
}

export interface ProcessPdfRentRollOptions {
  originalFilename: string;
  propertyName: string;
  asOfDate: string;
  pageCount: number;
  units: Omit<RentRollUnit, "unitCategory">[];
  warnings: string[];
  yardiDetails?: YardiRentDetail[];
  preserveExactFloorplans?: boolean;
}

interface CategoryDefinition {
  key: string;
  sqft: number | string | null;
}

interface CategorySummary {
  category: string;
  sqft: number | string | null;
  totalCount: number;
  occupiedCount: number;
  vacantCount: number;
  modelCount: number;
}

const CURRENT_RESIDENTS_MARKER = "current/notice/vacant residents";
const FUTURE_RESIDENTS_MARKER = "future residents/applicants";

const ONESITE_RENT_ROLL_MARKER = "rent roll detail";

function isOneSiteRentRoll(
  worksheet: ExcelJS.Worksheet
): boolean {
  for (let rowNumber = 1; rowNumber <= worksheet.rowCount; rowNumber += 1) {
    const row = worksheet.getRow(rowNumber);

    for (
      let columnNumber = 1;
      columnNumber <= worksheet.columnCount;
      columnNumber += 1
    ) {
      const text = getCellText(row.getCell(columnNumber))
        .trim()
        .toLowerCase();

      if (
        text.includes("rent roll detail") ||
        text.includes("floorplan") ||
        text.includes("trans code")
      ) {
        return true;
      }
    }
  }

  return false;
}
function getCellText(cell: ExcelJS.Cell): string {
  const value = cell.value;

  if (value === null || value === undefined) {
    return "";
  }

  if (typeof value === "string") {
    return value.trim();
  }

  if (typeof value === "number" || typeof value === "boolean") {
    return String(value).trim();
  }

  if (value instanceof Date) {
    return value.toISOString().trim();
  }

  if (typeof value === "object") {
    // Formula cell
    if ("result" in value) {
      const result = value.result;

      if (result === null || result === undefined) {
        return "";
      }

      return String(result).trim();
    }

    // Rich text cell
    if (
      "richText" in value &&
      Array.isArray(value.richText)
    ) {
      return value.richText
        .map((part) => part?.text ?? "")
        .join("")
        .trim();
    }

    // Hyperlink cell
    if ("text" in value) {
      const text = value.text;

      if (text === null || text === undefined) {
        return "";
      }

      return String(text).trim();
    }

    // Excel error cell
    if ("error" in value) {
      const error = value.error;

      if (error === null || error === undefined) {
        return "";
      }

      return String(error).trim();
    }
  }

  return "";
}

function normalizeChargeCodes(values: string[]): Set<string> {
  const normalized = values
    .flatMap((value) => value.split(","))
    .map((value) => value.trim().toLowerCase())
    .filter(Boolean);

  if (normalized.length === 0) {
    throw new Error("Enter at least one rent charge code before processing.");
  }

  return new Set(normalized);
}

function rowContainsMarker(
  row: ExcelJS.Row,
  marker: string,
  maxColumns = 14
): boolean {
  const target = marker.toLowerCase();

  for (let column = 1; column <= maxColumns; column += 1) {
    const value = getCellText(row.getCell(column)).toLowerCase();

    if (value.includes(target)) {
      return true;
    }
  }

  return false;
}

function findResidentDataBounds(
  worksheet: ExcelJS.Worksheet
): { startRow: number; endRow: number } {
  let startRow: number | null = null;
  let endRow = worksheet.rowCount;

  for (let rowNumber = 1; rowNumber <= worksheet.rowCount; rowNumber += 1) {
    const row = worksheet.getRow(rowNumber);

    if (
      startRow === null &&
      rowContainsMarker(row, CURRENT_RESIDENTS_MARKER)
    ) {
      startRow = rowNumber + 1;
      continue;
    }

    if (
      startRow !== null &&
      rowContainsMarker(row, FUTURE_RESIDENTS_MARKER)
    ) {
      endRow = rowNumber - 1;
      break;
    }
  }

  if (startRow === null) {
    throw new Error(
      'The workbook does not contain the required "Current/Notice/Vacant Residents" section.'
    );
  }

  return { startRow, endRow };
}

function isValidUnit(value: string): boolean {
  const normalized = value.trim();

  if (!normalized) {
    return false;
  }

  /*
   * The source Rent Roll can repeat its table headers throughout the
   * resident section. "Unit" matches the normal unit-character regex,
   * so explicitly reject it.
   */
  if (normalized.toLowerCase() === "unit") {
    return false;
  }

  return /^[A-Za-z0-9-]+$/.test(normalized);
}

function numericCellValue(cell: ExcelJS.Cell): number | null {
  if (typeof cell.value === "number" && Number.isFinite(cell.value)) {
    return cell.value;
  }

  const text = getCellText(cell)
    .replace(/\$/g, "")
    .replace(/,/g, "")
    .trim();

  if (!text) {
    return null;
  }

  const parsed = Number(text);

  return Number.isFinite(parsed) ? parsed : null;
}

/*
 * Unit types ending in letters + number + optional suffix are treated
 * as floor plans.
 *
 * Examples:
 *   A1   -> A1
 *   A1r  -> A1
 *   A1a  -> A1a
 *
 * A trailing "r" means renovated and joins the base floor plan.
 * Other suffixes remain separate.
 *
 * Unit types that do not match the expected floor-plan pattern fall
 * back to grouping by square footage.
 */
function getCategoryDefinition(
  unitType: string,
  sqft: number | string | null
): CategoryDefinition {
  const normalized = unitType.trim();

  // These source types need both complete plan identity and area.
  if (/^(?:dav(?:\d+b\d+b|com)|\d+\/\d+(?:\.\d+)?)$/i.test(normalized) && sqft != null && Number(sqft)>0) {
    return { key: `PLAN:${normalized.toUpperCase()}:${Number(sqft)}:`, sqft };
  }
  // Preserve complete bed/bath floorplan identity (e.g. 1B1B versus T1B1B).
  const bedBath = normalized.match(/^([A-Za-z]*)(\d+)B(\d+)B$/i);
  if (bedBath) {
    const [, prefix, beds, baths] = bedBath;
    return { key: `PLAN:${prefix.toUpperCase()}:${beds}:b${baths}`, sqft };
  }

  const match = normalized.match(/([A-Za-z]+)(\d+)([A-Za-z]*)$/);

  if (match) {
    const letters = match[1].toUpperCase();
    const number = match[2];
    const rawSuffix = match[3] ?? "";

    const suffix =
      rawSuffix.toLowerCase() === "r"
        ? ""
        : rawSuffix.toLowerCase();

    return {
      key: `PLAN:${letters}:${number}:${suffix}`,
      sqft,
    };
  }

  return {
    key: `SQFT:${String(sqft ?? "").trim()}`,
    sqft,
  };
}

function excelColumnLabel(index: number): string {
  let number = index + 1;
  let result = "";

  while (number > 0) {
    const remainder = (number - 1) % 26;
    result = String.fromCharCode(65 + remainder) + result;
    number = Math.floor((number - 1) / 26);
  }

  return result;
}

function floorPlanSortParts(key: string): {
  fallback: boolean;
  letters: string;
  number: number;
  suffix: string;
  sqft: number;
} {
  if (key.startsWith("PLAN:")) {
    const [, letters = "", number = "0", suffix = ""] = key.split(":");

    return {
      fallback: false,
      letters,
      number: Number(number),
      suffix,
      sqft: 0,
    };
  }

  const rawSqft = key.replace(/^SQFT:/, "");
  const parsedSqft = Number(rawSqft);

  return {
    fallback: true,
    letters: "",
    number: 0,
    suffix: "",
    sqft: Number.isFinite(parsedSqft)
      ? parsedSqft
      : Number.MAX_SAFE_INTEGER,
  };
}

function compareCategoryKeys(a: string, b: string): number {
  const left = floorPlanSortParts(a);
  const right = floorPlanSortParts(b);

  if (left.fallback !== right.fallback) {
    return left.fallback ? 1 : -1;
  }

  if (!left.fallback && !right.fallback) {
    const letterComparison = left.letters.localeCompare(right.letters);

    if (letterComparison !== 0) {
      return letterComparison;
    }

    if (left.number !== right.number) {
      return left.number - right.number;
    }

    return left.suffix.localeCompare(right.suffix);
  }

  return left.sqft - right.sqft;
}

function assignUnitCategories(units: RentRollUnit[]): void {
  const definitions = new Map<string, CategoryDefinition>();

  for (const unit of units) {
    const definition = getCategoryDefinition(unit.unitType, unit.sqft);

    if (!definitions.has(definition.key)) {
      definitions.set(definition.key, definition);
    }
  }

  const orderedKeys = Array.from(definitions.keys()).sort(compareCategoryKeys);

  const categoryByKey = new Map<string, string>();

  orderedKeys.forEach((key, index) => {
    categoryByKey.set(key, excelColumnLabel(index));
  });

  for (const unit of units) {
    const definition = getCategoryDefinition(unit.unitType, unit.sqft);

    unit.unitCategory = categoryByKey.get(definition.key) ?? "";
  }
}

// Condensed Excel export: explicit alternate heading, six-column unit table,
// and an unlabeled totals row. Never route ordinary charge-code reports here.
function findCondensedHeading(worksheet: ExcelJS.Worksheet): number | null {
  for (let n = 1; n <= Math.min(10, worksheet.rowCount); n += 1) {
    if (/current\s*\/\s*\/\s*vacant residents$/i.test(
      getCellText(worksheet.getRow(n).getCell(1))
    )) return n;
  }
  return null;
}

function directRows(sheet: ExcelJS.Worksheet, limit=sheet.rowCount): DirectCell[][] {
  return Array.from({length:Math.min(sheet.rowCount,limit)},(_,i)=>Array.from({length:sheet.columnCount},(_,j)=>{
    const cell=sheet.getRow(i+1).getCell(j+1);
    const v=cell.value;
    if(v instanceof Date || typeof v==='number' || typeof v==='string' || typeof v==='boolean' || v==null)return v;
    if(typeof v==='object' && 'result' in v){const result=v.result;if(result instanceof Date || typeof result==='number' || typeof result==='string' || typeof result==='boolean')return result;return getCellText(cell) || '[uncached formula]';}
    return getCellText(cell);
  }));
}
/** Detect the format from the original workbook, not from AI or output labels. */
export async function isCondensedRentRollWorkbook(input: Uint8Array): Promise<boolean> {
  const workbook = new ExcelJS.Workbook();
  await workbook.xlsx.load(input as unknown as ExcelJS.Buffer);
  const sheet = workbook.worksheets[0];
  return !!sheet && (directRentHeader(directRows(sheet,21)) !== null || (!isOneSiteRentRoll(sheet) && findCondensedHeading(sheet) !== null));
}

function extractCondensedUnits(
  worksheet: ExcelJS.Worksheet,
  heading: number
): { units: RentRollUnit[]; warnings: string[] } {
  const units: RentRollUnit[] = [];
  const seen = new Set<string>();
  const warnings = [
    "Condensed rent roll: column D is treated as reported rent; resident names, market rent and charge codes are not supplied. Occupancy is inferred from numeric rent versus explicit Vacant. Unlabeled column E is excluded from rent and retained in Original Rent Roll.",
  ];
  let totalFound = false;
  let extraTotal = 0;
  for (let n = heading + 1; n <= worksheet.rowCount; n += 1) {
    const row = worksheet.getRow(n);
    const unit = getCellText(row.getCell(1));
    const unitType = getCellText(row.getCell(2));
    const sqft = numericCellValue(row.getCell(3));
    const rent = numericCellValue(row.getCell(4));
    const status = getCellText(row.getCell(4));
    const extra = numericCellValue(row.getCell(5));
    let hasExtraColumns = false;
    for (let col = 7; col <= row.cellCount; col += 1) {
      if (getCellText(row.getCell(col))) hasExtraColumns = true;
    }
    if (!unit && !unitType && !status && sqft === null && extra === null &&
        !getCellText(row.getCell(6)) && !hasExtraColumns) continue;
    if (hasExtraColumns) {
      throw new Error(`Condensed rent roll: unexpected columns at row ${n}.`);
    }
    if (!unit && !unitType && sqft !== null && rent !== null && extra !== null && !totalFound) {
      totalFound = true;
      const actualSqft = units.reduce((sum, item) => sum + Number(item.sqft), 0);
      const actualRent = units.reduce((sum, item) => sum + item.rentAmount, 0);
      if (Math.abs(actualSqft - sqft) > 0.01 || Math.abs(actualRent - rent) > 0.01 || Math.abs(extraTotal - extra) > 0.01) {
        throw new Error(`Condensed rent roll validation failed: source totals do not reconcile with extracted rows (sqft ${actualSqft}/${sqft}, rent ${actualRent}/${rent}, unlabeled amount ${extraTotal}/${extra}).`);
      }
      continue;
    }
    const vacant = /^vacant$/i.test(status);
    if (totalFound || !isValidUnit(unit) || !unitType || sqft === null || sqft <= 0 ||
        (!vacant && (rent === null || rent < 0)) ||
        (getCellText(row.getCell(5)) !== "" && extra === null)) {
      throw new Error(`Condensed rent roll: unsupported or incomplete data at row ${n}.`);
    }
    if (seen.has(unit.toLowerCase())) throw new Error(`Condensed rent roll: duplicate unit ${unit}.`);
    seen.add(unit.toLowerCase());
    extraTotal += extra ?? 0;
    units.push({ unit, unitType, sqft, unitCategory: "", residentName: vacant ? "VACANT" : "", marketRent: null, chargeCode: "", rentAmount: vacant ? 0 : rent! });
  }
  if (!units.length || !totalFound) throw new Error("Condensed rent roll: unit rows or required totals row missing.");
  const labels = condensedCategoryLabels(units);
  units.forEach((unit, index) => { unit.unitCategory = labels[index]; });
  return { units, warnings };
}

function extractUnits(
  worksheet: ExcelJS.Worksheet,
  chargeCodes: Set<string>
): { units: RentRollUnit[]; warnings: string[] } {
  const { startRow, endRow } = findResidentDataBounds(worksheet);

  const units: RentRollUnit[] = [];
  const warnings: string[] = [];

  let rowNumber = startRow;

  while (rowNumber <= endRow) {
    const row = worksheet.getRow(rowNumber);
    const unit = getCellText(row.getCell(1));

    if (!unit || !isValidUnit(unit)) {
      rowNumber += 1;
      continue;
    }

    const unitType = getCellText(row.getCell(2));
    const sqftText = getCellText(row.getCell(3));
    const residentName = getCellText(row.getCell(5));
    const marketRent = numericCellValue(row.getCell(6));

    const matchedChargeCodes: string[] = [];
    let rentAmount = 0;

    /*
     * A unit can occupy several source rows because recurring charges
     * can appear below the main unit row. Sum every accepted rent charge
     * code for the unit (for example RENT + SUBRENT), while preserving
     * the existing behavior for units that only have one matching code.
     */
    let chargeRowNumber = rowNumber;

    while (chargeRowNumber <= endRow) {
      const chargeRow = worksheet.getRow(chargeRowNumber);

      if (chargeRowNumber > rowNumber) {
        const possibleNextUnit = getCellText(chargeRow.getCell(1));

        if (possibleNextUnit && isValidUnit(possibleNextUnit)) {
          break;
        }
      }

      const sourceChargeCode = getCellText(chargeRow.getCell(7));
      const normalizedCode = sourceChargeCode.toLowerCase();

      if (chargeCodes.has(normalizedCode)) {
        /*
         * Match the OG output: write normalized/lowercase charge codes
         * rather than preserving source capitalization such as RENT.
         */
        if (!matchedChargeCodes.includes(normalizedCode)) {
          matchedChargeCodes.push(normalizedCode);
        }

        rentAmount += numericCellValue(chargeRow.getCell(8)) ?? 0;
      }

      chargeRowNumber += 1;
    }

    const matchedChargeCode = matchedChargeCodes.join(", ");

    const residentUpper = residentName.toUpperCase();

    const occupied =
      residentName.length > 0 &&
      !residentUpper.includes("VACANT") &&
      !residentUpper.includes("MODEL");

    if (occupied && !matchedChargeCode) {
      warnings.push(
        `Unit ${unit} appears occupied but no matching rent charge code was found. Rent Amount was set to $0.`
      );
    }

    units.push({
      unit,
      unitType,
      sqft: numericCellValue(row.getCell(3)) ?? (sqftText || null),
      unitCategory: "",
      residentName,
      marketRent,
      chargeCode: matchedChargeCode,
      rentAmount,
    });

    rowNumber =
      chargeRowNumber > rowNumber
        ? chargeRowNumber
        : rowNumber + 1;
  }

  if (units.length === 0) {
    throw new Error(
      "No valid units were found in the Current/Notice/Vacant Residents section."
    );
  }

  assignUnitCategories(units);

  return { units, warnings };
}

function extractOneSiteUnits(
  worksheet: ExcelJS.Worksheet,
  chargeCodes: Set<string>
): { units: RentRollUnit[]; warnings: string[] } {
  const units: RentRollUnit[] = [];
  const warnings: string[] = [];

  const normalizeHeader = (value: string): string =>
    value
      .trim()
      .toLowerCase()
      .replace(/\s+/g, " ");

  /*
   * OneSite exports are not consistent about header layout.
   *
   * Some use one header row:
   *   Trans Code
   *   Lease Rent
   *
   * Others split headers across two rows:
   *   Trans
   *   Code
   *
   *   Lease
   *   Rent
   *
   * Find the table by looking for Unit + Floorplan, then build
   * combined header names from that row and the row above it.
   */
  let headerRowNumber: number | null = null;

  let unitColumn: number | null = null;
  let floorplanColumn: number | null = null;
  let sqftColumn: number | null = null;
  let statusColumn: number | null = null;
  let residentColumn: number | null = null;
  let marketRentColumn: number | null = null;
  let transCodeColumn: number | null = null;
  let rentAmountColumn: number | null = null;

  const maxHeaderRows = Math.min(worksheet.rowCount, 50);
  const maxColumns = Math.min(worksheet.columnCount, 50);

  for (
    let rowNumber = 1;
    rowNumber <= maxHeaderRows;
    rowNumber += 1
  ) {
    const row = worksheet.getRow(rowNumber);

    let candidateUnitColumn: number | null = null;
    let candidateFloorplanColumn: number | null = null;

    for (
      let columnNumber = 1;
      columnNumber <= maxColumns;
      columnNumber += 1
    ) {
      const text = normalizeHeader(
        getCellText(row.getCell(columnNumber))
      );

      if (text === "unit") {
        candidateUnitColumn = columnNumber;
      }

      if (
        text === "floorplan" ||
        text === "floor plan"
      ) {
        candidateFloorplanColumn = columnNumber;
      }
    }

    if (
      candidateUnitColumn === null ||
      candidateFloorplanColumn === null
    ) {
      continue;
    }

    headerRowNumber = rowNumber;
    unitColumn = candidateUnitColumn;
    floorplanColumn = candidateFloorplanColumn;

    /*
     * Build the effective header for every column.
     *
     * Example:
     *   row above = "Trans"
     *   current   = "Code"
     *   effective = "trans code"
     */
    for (
      let columnNumber = 1;
      columnNumber <= maxColumns;
      columnNumber += 1
    ) {
      const currentText = normalizeHeader(
        getCellText(row.getCell(columnNumber))
      );

      const previousText =
        rowNumber > 1
          ? normalizeHeader(
              getCellText(
                worksheet
                  .getRow(rowNumber - 1)
                  .getCell(columnNumber)
              )
            )
          : "";

      const combinedText = normalizeHeader(
        [previousText, currentText]
          .filter(Boolean)
          .join(" ")
      );

      const candidates = new Set([
        currentText,
        previousText,
        combinedText,
      ]);

      if (
        candidates.has("sqft") ||
        candidates.has("sq ft") ||
        candidates.has("sq. ft.") ||
        candidates.has("square feet") ||
        candidates.has("soft")
      ) {
        sqftColumn = columnNumber;
      }

      if (
        candidates.has("status") ||
        candidates.has("unit/lease status")
      ) {
        statusColumn = columnNumber;
      }

      if (
        candidates.has("name") ||
        candidates.has("resident") ||
        candidates.has("resident name")
      ) {
        residentColumn = columnNumber;
      }

      for (const candidate of candidates) {
        if (
          candidate === "market rent" ||
          candidate.includes("market +add") ||
          candidate.includes("market + add")
        ) {
          marketRentColumn = columnNumber;
        }

        if (
          candidate === "trans code" ||
          candidate === "transaction code"
        ) {
          transCodeColumn = columnNumber;
        }

        if (
          candidate === "lease rent" ||
          candidate === "charge amount" ||
          candidate === "rent amount"
        ) {
          rentAmountColumn = columnNumber;
        }
      }
    }

    /*
     * We found the real table only if the essential OneSite
     * columns can all be mapped.
     */
    if (
      sqftColumn !== null &&
      residentColumn !== null &&
      marketRentColumn !== null &&
      transCodeColumn !== null &&
      rentAmountColumn !== null
    ) {
      break;
    }

    /*
     * This Unit/Floorplan row wasn't a usable OneSite table.
     * Reset and continue searching.
     */
    headerRowNumber = null;
    unitColumn = null;
    floorplanColumn = null;
    sqftColumn = null;
    statusColumn = null;
    residentColumn = null;
    marketRentColumn = null;
    transCodeColumn = null;
    rentAmountColumn = null;
  }

  if (
    headerRowNumber === null ||
    unitColumn === null ||
    floorplanColumn === null ||
    sqftColumn === null ||
    residentColumn === null ||
    marketRentColumn === null ||
    transCodeColumn === null ||
    rentAmountColumn === null
  ) {
    throw new Error(
      "The OneSite Rent Roll table headers could not be identified."
    );
  }

  let rowNumber = headerRowNumber + 1;

  while (rowNumber <= worksheet.rowCount) {
    const row = worksheet.getRow(rowNumber);

    const unit = getCellText(
      row.getCell(unitColumn)
    );

    const unitType = getCellText(
      row.getCell(floorplanColumn)
    );

    const sqft = numericCellValue(
      row.getCell(sqftColumn)
    );

    /*
     * A real unit row requires Unit + Floorplan + Sq Ft.
     * Charge continuation rows therefore won't become units.
     */
    if (
      !unit ||
      !isValidUnit(unit) ||
      !unitType ||
      sqft === null
    ) {
      rowNumber += 1;
      continue;
    }

    const status =
      statusColumn !== null
        ? getCellText(row.getCell(statusColumn))
        : "";

    let residentName = getCellText(
      row.getCell(residentColumn)
    );

    const marketRent = numericCellValue(
      row.getCell(marketRentColumn)
    );

    const statusUpper = status.toUpperCase();

    if (statusUpper.includes("VACANT")) {
      residentName = residentName
        ? `VACANT - ${residentName}`
        : "VACANT";
    }

    if (statusUpper.includes("MODEL")) {
      residentName = residentName
        ? `MODEL - ${residentName}`
        : "MODEL";
    }

    const matchedChargeCodes: string[] = [];
    let rentAmount = 0;

    /*
     * Search the unit row and continuation rows for ALL accepted
     * charge codes entered by the user on the webpage. This supports
     * Section 8-style units where resident RENT and subsidy SUBRENT
     * must be combined into one Rent Amount.
     */
    let chargeRowNumber = rowNumber;

    while (chargeRowNumber <= worksheet.rowCount) {
      const chargeRow =
        worksheet.getRow(chargeRowNumber);

      if (chargeRowNumber > rowNumber) {
        const possibleNextUnit = getCellText(
          chargeRow.getCell(unitColumn)
        );

        const possibleNextFloorplan = getCellText(
          chargeRow.getCell(floorplanColumn)
        );

        const possibleNextSqft = numericCellValue(
          chargeRow.getCell(sqftColumn)
        );

        if (
          possibleNextUnit &&
          isValidUnit(possibleNextUnit) &&
          possibleNextFloorplan &&
          possibleNextSqft !== null
        ) {
          break;
        }

        /*
         * Don't use a future applicant's charge as the
         * current unit's rent.
         */
        if (statusColumn !== null) {
          const continuationStatus = getCellText(
            chargeRow.getCell(statusColumn)
          )
            .trim()
            .toLowerCase();

          if (
  continuationStatus === "applicant" ||
  continuationStatus === "former" ||
  continuationStatus === "*former"
) {
  break;
}
        }
      }

      const sourceChargeCode = getCellText(
        chargeRow.getCell(transCodeColumn)
      );

      const normalizedCode =
        sourceChargeCode.trim().toLowerCase();

      if (chargeCodes.has(normalizedCode)) {
        if (!matchedChargeCodes.includes(normalizedCode)) {
          matchedChargeCodes.push(normalizedCode);
        }

        rentAmount +=
          numericCellValue(
            chargeRow.getCell(rentAmountColumn)
          ) ?? 0;
      }

      chargeRowNumber += 1;
    }

    const matchedChargeCode = matchedChargeCodes.join(", ");

    const occupied =
      statusUpper.includes("OCCUPIED");

    if (occupied && !matchedChargeCode) {
      warnings.push(
        `Unit ${unit} appears occupied but no matching rent charge code was found. Rent Amount was set to $0.`
      );
    }

    units.push({
      unit,
      unitType,
      sqft,
      unitCategory: "",
      residentName,
      marketRent,
      chargeCode: matchedChargeCode,
      rentAmount,
    });

    rowNumber += 1;
  }

  if (units.length === 0) {
    throw new Error(
      "No valid units were found in the OneSite Rent Roll."
    );
  }

  assignUnitCategories(units);

  return { units, warnings };
}

function buildCategorySummary(units: RentRollUnit[]): CategorySummary[] {
  const summaries = new Map<string, CategorySummary>();

  for (const unit of units) {
    let summary = summaries.get(unit.unitCategory);

    if (!summary) {
      summary = {
        category: unit.unitCategory,
        sqft: unit.sqft,
        totalCount: 0,
        occupiedCount: 0,
        vacantCount: 0,
        modelCount: 0,
      };

      summaries.set(unit.unitCategory, summary);
    }

    // Unclassified units can have different areas. Never display the first as representative.
    if (summary.sqft !== unit.sqft) summary.sqft = null;
    summary.totalCount += 1;

    const resident = (unit.occupancy ?? unit.residentName).toUpperCase();

    if (resident.includes("VACANT")) {
      summary.vacantCount += 1;
    } else if (resident.includes("MODEL")) {
      summary.modelCount += 1;
    } else {
      summary.occupiedCount += 1;
    }
  }

  return Array.from(summaries.values()).sort((a, b) => {
    return a.category.localeCompare(b.category, undefined, {
      numeric: true,
    });
  });
}

function findSummaryGroupsBounds(
  worksheet: ExcelJS.Worksheet
): { startRow: number; endRow: number } | null {
  let startRow: number | null = null;

  for (let rowNumber = 1; rowNumber <= worksheet.rowCount; rowNumber += 1) {
    const value = getCellText(
      worksheet.getRow(rowNumber).getCell(1)
    );

    if (value.toLowerCase() === "summary groups") {
      startRow = rowNumber;
      break;
    }
  }

  if (startRow === null) {
    return null;
  }

  let endRow = Math.min(startRow + 7, worksheet.rowCount);

  for (
    let rowNumber = startRow;
    rowNumber <= worksheet.rowCount;
    rowNumber += 1
  ) {
    const value = getCellText(
      worksheet.getRow(rowNumber).getCell(1)
    );

    if (value.toLowerCase() === "totals:") {
      endRow = rowNumber;
      break;
    }
  }

  return { startRow, endRow };
}

function copySummaryGroups(
  sourceWorksheet: ExcelJS.Worksheet,
  targetWorksheet: ExcelJS.Worksheet
): number {
  const bounds = findSummaryGroupsBounds(sourceWorksheet);

  if (!bounds) {
    targetWorksheet.addRow(["Summary Groups"]);
    targetWorksheet.addRow([
      "Summary Groups section was not found in the source workbook.",
    ]);

    return 5;
  }

  for (
    let sourceRowNumber = bounds.startRow;
    sourceRowNumber <= bounds.endRow;
    sourceRowNumber += 1
  ) {
    const sourceRow = sourceWorksheet.getRow(sourceRowNumber);
    const values: unknown[] = [];

    for (let column = 1; column <= 14; column += 1) {
      values.push(sourceRow.getCell(column).value);
    }

    targetWorksheet.addRow(values);
  }

  /*
   * Match the OG workbook spacing:
   * leave two blank rows between Summary Groups and Unit Category.
   */
  return targetWorksheet.rowCount + 3;
}

function styleHeader(row: ExcelJS.Row): void {
  row.font = { bold: true };

  row.eachCell((cell) => {
    cell.alignment = {
      vertical: "middle",
      horizontal: "center",
    };
  });
}

function createCleanRentRollSheet(
  workbook: ExcelJS.Workbook,
  units: RentRollUnit[]
): void {
  const worksheet = workbook.addWorksheet("Clean Rent Roll");

  const header = worksheet.addRow([
    "Unit",
    "Unit Type",
    "Sq Ft",
    "Unit Category",
    "Resident Name",
    "Market Rent",
    "Charge Code",
    "Rent Amount",
  ]);

  styleHeader(header);

  for (const unit of units) {
    const row = worksheet.addRow([
      unit.unit,
      unit.unitType,
      unit.sqft,
      unit.unitCategory,
      unit.residentName,
      unit.marketRent,
      unit.chargeCode,
      unit.rentAmount,
    ]);

    /*
     * Keep unit identifiers as text so leading zeroes are not lost.
     */
    row.getCell(1).value = unit.unit;
    row.getCell(1).numFmt = "@";

    row.getCell(6).numFmt = '$#,##0.00';
    row.getCell(8).numFmt = '$#,##0.00';
  }

  /*
   * Match the OG output more closely.
   * No autofilter and no frozen header.
   */
  worksheet.getColumn(1).width = 7.14;
  worksheet.getColumn(2).width = 11.86;
  worksheet.getColumn(3).width = 7.57;
  worksheet.getColumn(4).width = 15.57;
  worksheet.getColumn(5).width = 34.43;
  worksheet.getColumn(6).width = 14.43;
  worksheet.getColumn(7).width = 14.43;
  worksheet.getColumn(8).width = 15;
}

function createSummarySheet(
  workbook: ExcelJS.Workbook,
  sourceWorksheet: ExcelJS.Worksheet,
  units: RentRollUnit[]
): void {
  const worksheet = workbook.addWorksheet("Summary");

  const categoryStartRow = copySummaryGroups(
    sourceWorksheet,
    worksheet
  );

  while (worksheet.rowCount < categoryStartRow - 1) {
    worksheet.addRow([]);
  }

  const header = worksheet.addRow([
    "Unit Category",
    "SQFT",
    "TotalCount",
    "OccupiedCount",
    "VacantCount",
    "ModelCount",
  ]);

  styleHeader(header);

  const summaries = buildCategorySummary(units);

  for (const summary of summaries) {
    worksheet.addRow([
      summary.category,
      summary.sqft,
      summary.totalCount,
      summary.occupiedCount,
      summary.vacantCount,
      summary.modelCount,
    ]);
  }

  const totalRow = worksheet.addRow([
    "TOTAL",
    "",
    summaries.reduce(
      (sum, item) => sum + item.totalCount,
      0
    ),
    summaries.reduce(
      (sum, item) => sum + item.occupiedCount,
      0
    ),
    summaries.reduce(
      (sum, item) => sum + item.vacantCount,
      0
    ),
    summaries.reduce(
      (sum, item) => sum + item.modelCount,
      0
    ),
  ]);

  totalRow.font = { bold: true };

  worksheet.getColumn(1).width = 22;
  worksheet.getColumn(2).width = 14;
  worksheet.getColumn(3).width = 14;
  worksheet.getColumn(4).width = 16;
  worksheet.getColumn(5).width = 14;
  worksheet.getColumn(6).width = 14;
}

function createPdfSummarySheet(
  workbook: ExcelJS.Workbook,
  units: RentRollUnit[],
  propertyName: string,
  asOfDate: string,
  preserveExactFloorplans = false
): void {
  const worksheet = workbook.addWorksheet("Summary");

  worksheet.addRow([
    propertyName || "Rent Roll",
  ]);

  if (asOfDate) {
    worksheet.addRow([
      `As Of: ${asOfDate}`,
    ]);
  }

  worksheet.addRow([]);

  const header = worksheet.addRow([
    "Unit Category",
    "SQFT",
    "TotalCount",
    "OccupiedCount",
    "VacantCount",
    "ModelCount",
  ]);

  styleHeader(header);

  const summaries = buildCategorySummary(units);
  // Exact labels follow A..Z, AA..AZ, not lexicographic A, AA, AB...
  if (preserveExactFloorplans) summaries.sort((a,b) => a.category.length-b.category.length || a.category.localeCompare(b.category));

  for (const summary of summaries) {
    worksheet.addRow([
      summary.category,
      summary.sqft,
      summary.totalCount,
      summary.occupiedCount,
      summary.vacantCount,
      summary.modelCount,
    ]);
  }

  const totalRow = worksheet.addRow([
    "TOTAL",
    "",
    summaries.reduce(
      (sum, item) => sum + item.totalCount,
      0
    ),
    summaries.reduce(
      (sum, item) => sum + item.occupiedCount,
      0
    ),
    summaries.reduce(
      (sum, item) => sum + item.vacantCount,
      0
    ),
    summaries.reduce(
      (sum, item) => sum + item.modelCount,
      0
    ),
  ]);

  totalRow.font = { bold: true };

  worksheet.getColumn(1).width = 22;
  worksheet.getColumn(2).width = 14;
  worksheet.getColumn(3).width = 14;
  worksheet.getColumn(4).width = 16;
  worksheet.getColumn(5).width = 14;
  worksheet.getColumn(6).width = 14;
}

function createPdfOriginalSourceSheet(
  workbook: ExcelJS.Workbook,
  originalFilename: string,
  propertyName: string,
  asOfDate: string,
  pageCount: number
): void {
  const worksheet = workbook.addWorksheet("Original Source");

  const title = worksheet.addRow([
    "Original Rent Roll Source",
  ]);

  title.font = {
    bold: true,
    size: 14,
  };

  worksheet.addRow([]);

  worksheet.addRow([
    "Source File",
    originalFilename,
  ]);

  worksheet.addRow([
    "Source Type",
    "PDF",
  ]);

  worksheet.addRow([
    "Property",
    propertyName || "",
  ]);

  worksheet.addRow([
    "As Of Date",
    asOfDate || "",
  ]);

  worksheet.addRow([
    "Page Count",
    pageCount,
  ]);

  worksheet.addRow([]);

  worksheet.addRow([
    "Note",
    "The original source was a PDF. The PDF was read directly and was not converted to Excel before processing.",
  ]);

  worksheet.getColumn(1).width = 20;
  worksheet.getColumn(2).width = 80;

  worksheet.getColumn(2).alignment = {
    wrapText: true,
    vertical: "top",
  };
}

/*
 * Copy the uploaded source worksheet into the generated workbook so the
 * final file always contains the original Rent Roll for reference.
 *
 * We copy:
 * - cell values and formulas
 * - cell styles
 * - number formats
 * - row heights
 * - row visibility
 * - column widths
 * - column visibility
 * - merged cells
 *
 * ExcelJS cannot guarantee a byte-for-byte clone of every Excel-specific
 * feature, but this preserves the worksheet content and normal formatting.
 */
function createOriginalRentRollSheet(
  workbook: ExcelJS.Workbook,
  sourceWorksheet: ExcelJS.Worksheet
): void {
  const worksheet = workbook.addWorksheet("Original Rent Roll");

  sourceWorksheet.columns.forEach((sourceColumn, index) => {
    const targetColumn = worksheet.getColumn(index + 1);

    if (sourceColumn.width !== undefined) {
      targetColumn.width = sourceColumn.width;
    }

    targetColumn.hidden = sourceColumn.hidden ?? false;
  });

  sourceWorksheet.eachRow(
    { includeEmpty: true },
    (sourceRow, rowNumber) => {
      const targetRow = worksheet.getRow(rowNumber);

      if (sourceRow.height !== undefined) {
        targetRow.height = sourceRow.height;
      }

      targetRow.hidden = sourceRow.hidden;

      sourceRow.eachCell(
        { includeEmpty: true },
        (sourceCell, columnNumber) => {
          const targetCell = targetRow.getCell(columnNumber);

          targetCell.value = sourceCell.value;

          if (sourceCell.style) {
            targetCell.style = {
              ...sourceCell.style,
            };
          }

          if (sourceCell.numFmt) {
            targetCell.numFmt = sourceCell.numFmt;
          }
        }
      );

      targetRow.commit();
    }
  );

  /*
   * Recreate merged ranges from the source worksheet.
   */
  const sourceModel = sourceWorksheet.model;

  for (const merge of sourceModel.merges ?? []) {
    try {
      worksheet.mergeCells(merge);
    } catch {
      /*
       * A malformed or unsupported merge should not prevent the Rent Roll
       * from being processed.
       */
    }
  }
}

export async function buildPdfRentRollWorkbook(
  options: ProcessPdfRentRollOptions
): Promise<ProcessRentRollResult> {
  const units: RentRollUnit[] = options.units.map(
    (unit) => ({
      ...unit,
      unitCategory: "",
    })
  );

  if (units.length === 0) {
    throw new Error(
      "No Rent Roll units were supplied for workbook generation."
    );
  }

  // This OneSite layout has meaningful complete floorplan identifiers,
  // including distinct plans with equal SQFT. Leave all other paths unchanged.
  if (options.preserveExactFloorplans) {
    const labels = exactOneSiteCategoryLabels(units);
    units.forEach((unit, index) => { unit.unitCategory = labels[index]; });
  } else {
    assignUnitCategories(units);
  }

  const outputWorkbook = new ExcelJS.Workbook();

  /*
   * Keep the same basic sheet order as the Excel workflow:
   *
   * 1. Summary
   * 2. Clean Rent Roll
   * 3. Original Source
   */
  createPdfSummarySheet(
    outputWorkbook,
    units,
    options.propertyName,
    options.asOfDate,
    options.preserveExactFloorplans
  );

  createCleanRentRollSheet(
    outputWorkbook,
    units
  );

  createPdfOriginalSourceSheet(
    outputWorkbook,
    options.originalFilename,
    options.propertyName,
    options.asOfDate,
    options.pageCount
  );

  if (options.yardiDetails) {
    const source = outputWorkbook.getWorksheet("Original Source")!;
    source.addRow([]);
    source.addRow(["Yardi source detail (future applicants are reference-only)"]);
    styleHeader(source.addRow(["Section", "Unit", "Sq Ft", "Tenant Name", "Actual Rent", "Actual Rent / Sq Ft", "Subsidy", "Tenant Deposit", "Other Deposit", "Misc", "Misc / Sq Ft", "Move In", "Lease Expiration", "Move Out", "Balance"]));
    for (const r of options.yardiDetails) {
      const row = source.addRow([r.section, r.unit, r.sqft, r.residentName, r.actualRent, r.actualRentPerSqft, r.subsidy, r.tenantDeposit, r.otherDeposit, r.misc, r.miscPerSqft, r.moveIn, r.leaseExpiration, r.moveOut, r.balance]);
      for (const i of [5,6,7,8,9,10,11,15]) row.getCell(i).numFmt = "#,##0.00;[Red](#,##0.00)";
    }
    for (let i=3; i<=15; i++) source.getColumn(i).width = i === 4 ? 34 : 20;
    source.addRow([]);
    for (const warning of options.warnings) source.addRow(["Warning", warning]);
  }

  const output =
    await outputWorkbook.xlsx.writeBuffer();

  const sourceBaseName =
    options.originalFilename.replace(/\.pdf$/i, "");

  return {
    buffer: Buffer.from(output),
    outputFilename: `${sourceBaseName}_Clean.xlsx`,
    warnings: options.warnings,
    unitCount: units.length,
  };
}

export async function processRentRoll(
  input: Buffer,
  originalFilename: string,
  options: ProcessRentRollOptions
): Promise<ProcessRentRollResult> {
  const chargeCodes = normalizeChargeCodes(options.chargeCodes);

  const sourceWorkbook = new ExcelJS.Workbook();

  await sourceWorkbook.xlsx.load(
    input as unknown as ExcelJS.Buffer
  );

  const sourceWorksheet = sourceWorkbook.worksheets[0];

 if (!sourceWorksheet) {
  throw new Error(
    "The uploaded workbook does not contain a worksheet."
  );
}

const directHeader = directRentHeader(directRows(sourceWorksheet,21));
const direct = directHeader ? parseDirectRentRows(directRows(sourceWorksheet)) : null;
if (direct) { const labels=condensedCategoryLabels(direct.units); direct.units.forEach((u,i)=>{u.unitCategory=labels[i];}); }
const oneSite = !direct && isOneSiteRentRoll(sourceWorksheet);
const condensedHeading = oneSite ? null : findCondensedHeading(sourceWorksheet);
// Existing recognized formats retain priority. Generic tables must explicitly identify unit, status and rent.
const legacyHeading = Array.from({length:Math.min(sourceWorksheet.rowCount,30)},(_,i)=>getCellText(sourceWorksheet.getRow(i+1).getCell(1))).some(v=>/current\/notice\/vacant residents/i.test(v));
const generic = !direct && !oneSite && condensedHeading === null && !legacyHeading && genericRentHeader(directRows(sourceWorksheet,21)) ? parseGenericRentRows(directRows(sourceWorksheet)) : null;
if(generic){const known=generic.units.filter(u=>u.unitType&&u.sqft!==null);const labels=condensedCategoryLabels(known);known.forEach((u,i)=>{u.unitCategory=labels[i];});}
const { units, warnings } = direct ?? generic ?? (oneSite
  ? extractOneSiteUnits(sourceWorksheet, chargeCodes)
  : condensedHeading !== null
    ? extractCondensedUnits(sourceWorksheet, condensedHeading)
    : extractUnits(sourceWorksheet, chargeCodes));

  if (oneSite) {
  let expectedUnitCount: number | null = null;

  for (
    let rowNumber = 1;
    rowNumber <= sourceWorksheet.rowCount;
    rowNumber += 1
  ) {
    const row = sourceWorksheet.getRow(rowNumber);

    for (
      let columnNumber = 1;
      columnNumber <= sourceWorksheet.columnCount;
      columnNumber += 1
    ) {
      const text = getCellText(
        row.getCell(columnNumber)
      )
        .replace(/\s+/g, " ")
        .trim();

      if (
        !/totals\s*\/\s*averages:/i.test(text)
      ) {
        continue;
      }

      const inlineMatch = text.match(
        /totals\s*\/\s*averages:\s*(\d{1,5})\b/i
      );

      if (inlineMatch) {
        expectedUnitCount = Number(inlineMatch[1]);
        break;
      }

      for (
        let candidateColumn = columnNumber + 1;
        candidateColumn <= sourceWorksheet.columnCount;
        candidateColumn += 1
      ) {
        const candidate = numericCellValue(
          row.getCell(candidateColumn)
        );

        if (
          candidate !== null &&
          Number.isInteger(candidate) &&
          candidate > 0
        ) {
          expectedUnitCount = candidate;
          break;
        }
      }

      break;
    }

    if (expectedUnitCount !== null) {
      break;
    }
  }

  if (
    expectedUnitCount !== null &&
    units.length !== expectedUnitCount
  ) {
    throw new Error(
      `OneSite Rent Roll validation failed: the source summary reports ${expectedUnitCount} physical units, but the parser found ${units.length}. No Clean Rent Roll was generated.`
    );
  }
}

  const outputWorkbook = new ExcelJS.Workbook();

  /*
   * Sheet order intentionally matches the OG workflow:
   *
   * 1. Summary
   * 2. Clean Rent Roll
   * 3. Original Rent Roll
   */
  createSummarySheet(
    outputWorkbook,
    sourceWorksheet,
    units
  );

  createCleanRentRollSheet(
    outputWorkbook,
    units
  );


createOriginalRentRollSheet(
  outputWorkbook,
  sourceWorksheet
);
if(generic){const summary=outputWorkbook.getWorksheet('Summary')!;summary.addRow([]);for(const warning of generic.warnings)summary.addRow(['WARNING',warning]);}


  const output = await outputWorkbook.xlsx.writeBuffer();

  const sourceBaseName = originalFilename.replace(
    /\.xlsx$/i,
    ""
  );

  return {
    buffer: Buffer.from(output),
    outputFilename: `${sourceBaseName}_Clean.xlsx`,
    warnings,
    unitCount: units.length,
  };
}
