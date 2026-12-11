/** Condensed reports identify a floor plan by the complete source type and area. */
export function condensedCategoryLabels<T extends { unitType: string | null; sqft: number | string | null }>(units: readonly T[]): string[] {
  const identity = (unit: T) => {
    const type = (unit.unitType ?? '').trim().toLowerCase();
    const area = Number(unit.sqft);
    if (!type || !Number.isFinite(area) || area <= 0) throw new Error('Condensed rent roll: missing or invalid floor plan identity.');
    return { type, area, key: JSON.stringify([type, area]) };
  };
  const identities = units.map(identity);
  const distinct = [...new Map(identities.map(item => [item.key, item])).values()];
  distinct.sort((a,b) => a.type.localeCompare(b.type, 'en', {numeric:true}) || a.area-b.area);
  const labels = new Map(distinct.map((item,index) => {
    let n=index+1, label='';
    while(n>0){ n--; label=String.fromCharCode(65+n%26)+label; n=Math.floor(n/26); }
    return [item.key,label] as const;
  }));
  return identities.map(item => labels.get(item.key)!);
}
