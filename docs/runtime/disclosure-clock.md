# Disclosure timing before interpreting a risk miss

Recorded before computing the timing split or its placebo. This secondary analysis follows the known nine nearby results disclosures and 23 budget misses. It cannot serve as an untouched holdout.

Use the immutable reviewed event slots, including the original controls, from the five scored groups. Restrict the paired summary to matched sets. Keep reused controls in their original sets. Keep the original ±1 calendar-day filing window around the worst stock contribution. For a placebo use the same firms, shifts and control slots with every anchor moved exactly five XNYS sessions earlier. A shifted anchor may precede portfolio entry. It is a calendar diagnostic only.

Join original 8-K filings by CIK, accession and filing date. Require a nonempty item list or a reviewed confirmation for Item 2.02. Use the existing first-session rule, strictly after the later of filing date and acceptance date. Prefer the original reviewed SEC wall clock. Treat a mirror timestamp as provisional only if its UTC and Eastern date interpretations lead to the same first usable session. Preserve missing or ambiguous item, date and timestamp evidence as unknown. Do not infer an announcement time from a filing date. No announcement-feed substitution.

Assign each slot one class. With any unresolved potentially relevant record classify it as unknown. With no 2.02 classify it as none. Otherwise compare the earliest first usable session to the anchor and classify as earlier, same or later. Only earlier or same can count as available by that session. For each matched set compute its case indicator minus the mean of its controls. Average over sets. Bound the contrast by treating unknown cases as unavailable and unknown controls as available for the lower endpoint, and reversing these assignments for the upper endpoint. Report the placebo identically and subtract intervals conservatively. Recompute timing and arithmetic in base R on anonymous rows. Report counts even when uncertainty is wide. No causal inference, trading signal, model change, post-selection retuning or changes to any sealed judgment.

## Results after bb93bd4

VERIFIED for engineering and independent arithmetic. The test uses 23 matched sets and 114 control slots. Under the original nearby-filing definition nine misses had a linked item. With the tighter visibility test one case had an item available on that session, seven later, four unresolved and eleven without a nearby results item. No case had an item available earlier within the defined window. Among controls the corresponding counts were four, four, nine and 97. Some acceptance dates still depend on a single provisional mirror.

Case-minus-control differences in availability span −7.11 to +18.33 percentage points. The prior-week placebo spans −3.96 to +7.83. The conservative difference spans −14.94 to +22.30. These are missing-data bounds, not sampling intervals. The sign is unidentified. An actual release could precede its 8-K. This result supplies no basis for a new risk waiver or an advance warning rule.

Base R compared anonymized availability cutoffs to the previous trading session and anchor, then recomputed the two matched contrasts. It shares the document join with Python. The updated regression checks passed 111 Python and 214 Rust tests. The command below writes only aggregate counts to the terminal. Private evidence stays outside the checkout.

```text
$ research-rs events --verify-r --verbose
[stdout]
  OPENBB   /   披露时点    离线
────────────────────────────────────────────────────────────────────────────────────────────────
  23 次漏判   ·   114 个匹配对照位置
  8-K 业绩披露  ·  申报与受理均完成后的下一个交易日可用

  ──  风险日
  漏判   更早 0   当日 1   之后 7   未知 4   无对应项 11
  对照   更早 0   当日 4   之后 4   未知 9   无对应项 97
  可见比例差范围   [-7.11, 18.33] 个百分点
  原始时点关联 4 次  ·  镜像时点关联 12 次

  ──  对照日  /  提前五个交易日
  漏判   更早 0   当日 1   之后 0   未知 1   无对应项 21
  对照   更早 0   当日 1   之后 1   未知 9   无对应项 103
  可见比例差范围   [-3.96, 7.83] 个百分点
  原始时点关联 0 次  ·  镜像时点关联 3 次

  ──  扣除对照日差值
  差值范围   [-14.94, 22.30] 个百分点
  范围来自未知记录的两种极端归类。对照可能重复使用。
  申报时点与首次发布时点可能不同，不能据此推断因果。
  ✓ R 复核了交易日归类及匹配差值

  历史 USD  ·  无实时行情  ·  执行关闭
[stderr]
[exit 0]
```
