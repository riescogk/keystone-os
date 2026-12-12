import { getDocumentProxy } from 'unpdf';
import { parsePositionedOneSite, type PositionedPage } from './positionedOneSite';

/** Use the same PDF.js engine already supplied by unpdf, but retain column positions. */
export async function extractPositionedOneSitePdf(input: Buffer, chargeCodes: ReadonlySet<string>) {
  const pdf = await getDocumentProxy(new Uint8Array(input));
  try {
    const pages: PositionedPage[] = [];
    for (let number = 1; number <= pdf.numPages; number++) {
      const page = await pdf.getPage(number);
      const viewport = page.getViewport({ scale: 1 });
      const content = await page.getTextContent();
      const items: PositionedPage['items'] = [];
      for (const item of content.items) {
        if (!('str' in item) || !item.str.trim()) continue;
        const [x, y] = viewport.convertToViewportPoint(item.transform[4], item.transform[5]);
        items.push({ text: item.str, x, y });
      }
      pages.push({ width: viewport.width, height: viewport.height, items });
    }
    return parsePositionedOneSite(pages, chargeCodes);
  } finally {
    await pdf.destroy();
  }
}
