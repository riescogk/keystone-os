import { condensedCategoryLabels } from "../rent-roll/condensedCategories";
import type { RentRollVerificationDocument, RentRollVerificationUnit } from "./rentRollTypes";

interface CategoryDefinition {
  key: string;
}

function categoryDefinition(unitType: string | null, sqft: number | string | null): CategoryDefinition {
  const normalized = (unitType ?? "").trim();

  // Preserve both BD/BA and square footage for fraction-style floorplans
  // (for example, 2/3.50). This is intentionally narrow so Davis identifiers
  // such as dav0b1b continue through their existing category logic.
  const fractionalBedBath = normalized.match(/^(\d+(?:\.\d+)?)\s*\/\s*(\d+(?:\.\d+)?)$/);
  const normalizedSqft = Number(String(sqft ?? "").replace(/,/g, "").trim());
  if (
    fractionalBedBath &&
    sqft != null &&
    Number.isFinite(normalizedSqft) &&
    normalizedSqft > 0
  ) {
    const planIdentity = `${fractionalBedBath[1]}/${fractionalBedBath[2]}`;
    return { key: `PLAN:${planIdentity}:${normalizedSqft}` };
  }
  // Preserve complete bed/bath floorplan identity (e.g. 1B1B versus T1B1B).
  // DAV identifiers use a separate condensed categorization rule.
  const bedBath = normalized.match(/^([A-Za-z]*)(\d+)B(\d+)B$/i);

  if (bedBath && !/^dav$/i.test(bedBath[1])) {
    const [, prefix, beds, baths] = bedBath;
    return { key: `PLAN:${prefix.toUpperCase()}:${beds}:b${baths}` };
  }
  const match = normalized.match(/([A-Za-z]+)(\d+)([A-Za-z]*)$/);

  if (match) {
    const letters = match[1].toUpperCase();
    const number = match[2];
    const rawSuffix = match[3] ?? "";
    const suffix = rawSuffix.toLowerCase() === "r" ? "" : rawSuffix.toLowerCase();
    return { key: `PLAN:${letters}:${number}:${suffix}` };
  }

  return { key: `SQFT:${String(sqft ?? "").trim()}` };
}

function sortParts(key: string) {
  if (key.startsWith("PLAN:")) {
    const [, letters = "", number = "0", suffix = ""] = key.split(":");
    return { fallback: false, letters, number: Number(number), suffix, sqft: 0 };
  }

  const parsedSqft = Number(key.replace(/^SQFT:/, ""));
  return {
    fallback: true,
    letters: "",
    number: 0,
    suffix: "",
    sqft: Number.isFinite(parsedSqft) ? parsedSqft : Number.MAX_SAFE_INTEGER,
  };
}

function compareKeys(a: string, b: string): number {
  const left = sortParts(a);
  const right = sortParts(b);

  if (left.fallback !== right.fallback) {
    return left.fallback ? 1 : -1;
  }
  if (!left.fallback && !right.fallback) {
    const letters = left.letters.localeCompare(right.letters);
    if (letters !== 0) return letters;
    if (left.number !== right.number) return left.number - right.number;
    return left.suffix.localeCompare(right.suffix);
  }
  return left.sqft - right.sqft;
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

/**
 * Apply only Keystone's deterministic display-category rule to the AI-extracted
 * source data. The AI remains responsible for the actual source extraction.
 * This prevents meaningless category mismatches when category letters are not
 * present in the source document itself.
 */
export function deriveRentRollCategoriesFromAI(
  document: RentRollVerificationDocument,
  condensed = false
): RentRollVerificationDocument {
  if (condensed) {
    const labels = condensedCategoryLabels(document.units);
    return { ...document, units: document.units.map((unit, index) => ({ ...unit, unitCategory: labels[index] })) };
  }
  const definitions = new Set<string>();
  for (const unit of document.units) {
    definitions.add(categoryDefinition(unit.unitType, unit.sqft).key);
  }

  const ordered = [...definitions].sort(compareKeys);
  const categoryByKey = new Map(ordered.map((key, index) => [key, excelColumnLabel(index)]));

  const units: RentRollVerificationUnit[] = document.units.map((unit) => ({
    ...unit,
    unitCategory: unit.unitCategory ?? categoryByKey.get(categoryDefinition(unit.unitType, unit.sqft).key) ?? null,
  }));

  return { ...document, units };
}
