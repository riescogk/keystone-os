import { getDocumentProxy } from 'unpdf';
import { additionalPdfKind, parseAdditionalPdf } from './additionalPdfLayouts';
import { isActualUtilityPdf, parseActualUtilityPdf } from './wymanPdf';
import type { PositionedPage } from './positionedOneSite';
export async function extractAdditionalPdf(input:Buffer, text:string) {
 const kind=additionalPdfKind(text);const actualUtility=!kind && isActualUtilityPdf(text);if(!kind&&!actualUtility)return null;
 const pdf=await getDocumentProxy(new Uint8Array(input));
 try {const pages:PositionedPage[]=[];for(let n=1;n<=pdf.numPages;n++){
  const page=await pdf.getPage(n);const viewport=page.getViewport({scale:1});const content=await page.getTextContent();const items:PositionedPage['items']=[];
  for(const item of content.items){if(!('str' in item)||!item.str.trim())continue;const [x,y]=viewport.convertToViewportPoint(item.transform[4],item.transform[5]);items.push({text:item.str,x,y});}
  pages.push({width:viewport.width,height:viewport.height,items});
 }return actualUtility ? parseActualUtilityPdf(pages) : parseAdditionalPdf(pages,kind!);}finally{await pdf.destroy();}
}
