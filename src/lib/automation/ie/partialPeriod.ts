// Explicit short periods only. Never equate a partial period with a true T12.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTH = "(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)";
const RANGE = new RegExp(`^${MONTH}(?:\\s+(\\d{4}))?\\s*[-–—]\\s*${MONTH}\\s+(\\d{4})$`, "i");

export function parsePartialPeriod(label: string) {
  const match = RANGE.exec(label.trim());
  if (!match) return null;
  const startMonth = MONTHS.findIndex(m => m.toLowerCase() === match[1].slice(0, 3).toLowerCase());
  const endMonth = MONTHS.findIndex(m => m.toLowerCase() === match[3].slice(0, 3).toLowerCase());
  const startYear = Number(match[2] ?? match[4]);
  const endYear = Number(match[4]);
  const start = startYear * 12 + startMonth;
  const end = endYear * 12 + endMonth;
  const count = end - start + 1;
  if (count < 1 || count >= 12) return null;
  return { start, count, label: `${MONTHS[startMonth]} ${startYear}–${MONTHS[endMonth]} ${endYear}` };
}

export function confirmedPartialPeriodLabel(
  periodText: string,
  months: Array<{ month: string; year: string } | null>
): string | null {
  // Require an explicit start year and a complete, contiguous matching header.
  const match = /^Period\s*=\s*(.+)$/i.exec(periodText.trim());
  if (!match || !/^[A-Za-z]+\s+\d{4}\s*[-–—]/.test(match[1])) return null;
  const period = parsePartialPeriod(match[1]);
  if (!period || months.length !== period.count) return null;
  const matches = months.every((month, index) => {
    if (!month) return false;
    const monthIndex = MONTHS.indexOf(month.month);
    return monthIndex >= 0 && Number(month.year) * 12 + monthIndex === period.start + index;
  });
  return matches ? period.label : null;
}
