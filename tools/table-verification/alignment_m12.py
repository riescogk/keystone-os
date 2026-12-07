"""M1.2 conservative row alignment for Word EMF/WMF text fragments.

This module assigns sparse value-bearing rows to positional columns only when
there is a well-separated, monotonic mapping. It does not infer merged cells or
certify clipping, display visibility, or Word page number.
"""
from __future__ import annotations

import collections
import itertools
import math
import statistics
from typing import Any


def _finite_x(fragment: dict) -> float | None:
    try:
        x = float(fragment['x'])
        return x if math.isfinite(x) and abs(x) < 10**7 else None
    except (ValueError, TypeError, KeyError):
        return None


def _anchors(rows: list[list[dict]]) -> tuple[list[float], int]:
    # Establish a dominant width from repeated body rows, not one-off titles.
    counts = collections.Counter(len(r) for r in rows if 2 <= len(r) <= 24 and all(_finite_x(f) is not None for f in r))
    if not counts:
        return [], 0
    ncols = max(counts, key=lambda k: (counts[k], k))
    full_rows = [r for r in rows if len(r) == ncols and all(_finite_x(f) is not None for f in r)]
    if not full_rows:
        return [], ncols
    result = [round(statistics.median(_finite_x(r[j]) for r in full_rows), 2) for j in range(ncols)]
    if any(result[j] >= result[j+1] for j in range(ncols-1)):
        return [], ncols
    return result, ncols


def _normalized_distance(x: float, j: int, anchors: list[float]) -> float:
    gap_left = anchors[j]-anchors[j-1] if j else float('inf')
    gap_right = anchors[j+1]-anchors[j] if j+1<len(anchors) else float('inf')
    # The nearest adjacent column controls maximum acceptable drift.
    gap = min(gap_left, gap_right)
    if not math.isfinite(gap):
        gap = 80.0
    return abs(x-anchors[j])/max(10.0, gap)


def _sparse_alignment(row: list[dict], anchors: list[float]) -> tuple[list[int] | None, str, float | None]:
    n=len(anchors); m=len(row)
    if not n or m>n or m<2: return None, 'insufficient_fragments', None
    xvals=[_finite_x(f) for f in row]
    if any(v is None for v in xvals): return None, 'invalid_coordinate', None
    # Avoid combinatorial explosion on malformed graphical rows.
    if math.comb(n,m)>100_000:return None,'too_many_assignments',None
    candidates=[]
    for mapping in itertools.combinations(range(n),m):
        distances=[_normalized_distance(xvals[k],j,anchors) for k,j in enumerate(mapping)]
        # Any one far-off fragment defeats confident alignment.
        if max(distances)>0.63:continue
        candidates.append((sum(v*v for v in distances),mapping,max(distances)))
    if not candidates:return None,'no_confident_column_fit',None
    candidates.sort()
    best=candidates[0]
    if len(candidates)>1 and candidates[1][0]-best[0]<0.18:
        return None,'ambiguous_column_candidates',round(best[0],3)
    return [j+1 for j in best[1]], 'provisional_sparse_alignment',round(best[0],3)


def vector_grid(item: dict) -> dict | None:
    rows=item.get('raw_vector_rows',[])
    if not rows:return None
    anchors,ncols=_anchors(rows)
    if not anchors:
        return {'status':'ambiguous_anchors','column_anchors':[], 'rows':[],
                'row_count_hint':len(rows),'column_count_hint':ncols,
                'warning':'Insufficient repeated positional columns; raw fragments are preserved.'}
    rendered=[]
    full_count=0
    sparse_resolved=0
    ambiguous_count=0
    unresolved_fragments=0
    for rownum,rr in enumerate(rows,1):
        kind='needs_alignment_review';mapping=None;score=None
        if len(rr)==ncols and all(_finite_x(f) is not None for f in rr):
            # Validate that order-preserving full rows are not wildly shifted.
            drift=max(_normalized_distance(_finite_x(f),i,anchors) for i,f in enumerate(rr))
            if drift<=0.90:
                mapping=list(range(1,ncols+1));kind='provisional_full_width';full_count+=1
            else:
                kind='full_width_position_conflict'
        elif 2<=len(rr)<ncols:
            mapping,kind,score=_sparse_alignment(rr,anchors)
            if mapping is not None:sparse_resolved+=1
        elif len(rr)==1:
            kind='title_or_single_value_unassigned'
        else:
            kind='multi_fragment_or_merged_row_unassigned'
        if mapping is None:
            ambiguous_count+=1;unresolved_fragments+=len(rr)
        cells=[]
        for k,f in enumerate(rr):
            cells.append({'row_index':rownum,'column_index':mapping[k] if mapping else None,
                          'raw_display_text':f.get('text',''),
                          'vector_x':f.get('x'), 'vector_y':f.get('y'),
                          'assignment':kind})
        rendered.append({'row_index':rownum,'status':kind,'alignment_cost':score,'cells':cells})
    ratio=full_count/max(1,len(rows))
    return {'status':'provisional' if ratio>=0.6 and ambiguous_count<=len(rows)*0.4 else 'needs_alignment_review',
            'row_count_hint':len(rows),'column_count_hint':ncols,
            'column_anchors':anchors,'full_width_rows':full_count,
            'full_width_row_ratio':round(ratio,3),'resolved_sparse_rows':sparse_resolved,
            'unresolved_rows':ambiguous_count,'unresolved_fragments':unresolved_fragments,
            'rows':rendered,'boundary_confidence':'provisional_only',
            'warning':'Columns are heuristically inferred from repeated EMF text coordinates. Sparse assignments are provisional, and merged headers, clipping, hidden text and page positions are NOT certified.'}
