# Manager marks withheld from formation

Question after scoring the two historical releases. Do reported quarter-end
values support the quote units when no agreement rule was used to choose
the reporting managers? Keep this result out of both investment samples.

Use the distinct quarter, ticker, CUSIP and class in the two candidate sets.
Use only a single mapping per issuer and quarter. Consider 2014 Q1 through
2019 Q3, deduplicating any repeated manager CIK. Exclude every manager in
either formation source, even those that produced no eligible links. Use
original master-index-matched 13F-HR reports filed within 45 days, finalized
row and value controls, positive integral shares, thousands of dollars and
unambiguous common classes. Require sole discretion, no options, no other
manager, no confidential omission and no amendment through the end of the
archive. This last filter is retrospective. Do not select positions on
agreement with the quote, provider price flags or the future return.

For each new manager compare reported USD value to shares times closing
price. Allow half a reporting unit ($500) plus half a cent per share.
Tabulate all comparisons. For a security-quarter require three managers
for a majority diagnostic. Report ties separately. Keep dates where some
managers disagree. Do not infer a missing corporate action, authenticate
the close or infer that managers used different vendors. Report units can
be inferred by the provider and holdings are selected on earlier marks.
No outcome or selection changes. NO_ACTION.

Process the actual occupied quarters returned by the private extraction.
Each comparison produces an immutable checkpoint. Combine all partitions
immediately and independently recalculate counts from position rows in R.
Any missing partition invalidates the aggregate. Empty selections remain
visible and cannot be converted to passing evidence.
