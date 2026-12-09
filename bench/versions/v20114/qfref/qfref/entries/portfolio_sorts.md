# Portfolio sorts: buckets from ranks, independent versus dependent (conditional) double sorts

The task description inside <task_instructions> takes priority over this card: where it gives a different formula, input, setting or convention, follow the task description.

## Topic 1: Bucket labels from ranks

**Purpose:** Assign each name of a cross-section to one of k buckets (quintiles, deciles, terciles) deterministically.

**When to use:** Any sort of a cross-section into quantile buckets at each formation date.

**Constraints:**
- Buckets are formed per formation date, on the names eligible at that date only (every input the bucket and the return need is present).
- When the task gives a bucket formula, use it. A common rank formula: sort the n names by the signal (ascending, stable), break ties by a stated key or else by the identifier, number them r = 0..n-1, and set bucket = min(k, floor(k·r/n) + 1). Bucket 1 holds the lowest signal values.
- `pd.qcut` bins by value, not by rank: with ties it can raise or give unequal bucket sizes, and its edges differ from the rank formula. Use rank labels when the task fixes the formula or asks for deterministic results.
- With fewer than k names at a date, some buckets are empty; the task says whether that date is skipped.

**How to implement:**
1. Filter to eligible names at the date.
2. Sort by (signal, tie-break key) with a stable sort and compute r = 0..n-1.
3. Apply the bucket formula.

**Double check:** For one date, print n and the size of every bucket. With the rank formula the sizes differ by at most 1; if not, the labels came from values (qcut) or from a different n.

## Topic 2: Independent versus dependent (conditional, sequential) double sorts

**Purpose:** Build the two-way portfolios the task describes.

**When to use:** A task sorts on two signals: "double sort", "dependent sort", "conditional sort", "sort first on X, then on Y", "within each X bucket".

**Constraints:**
- **Independent double sort:** bucket each signal on the full eligible cross-section separately; a portfolio is the intersection of one bucket of each. Cells can be thin or empty when the signals are correlated.
- **Dependent (conditional, sequential) double sort:** bucket on the first signal; then, inside each first-signal bucket, bucket on the second signal using only the names in that bucket (the rank n of the second sort is the size of that first bucket). Every first bucket is split evenly, so a cell is empty only when its first bucket has fewer names than the number of second-sort buckets.
- Wording that names an order ("X first", "conditional on X", "within each X group", "sequential") means a dependent sort on X then Y. A dependent sort on X then Y differs from one on Y then X.
- A portfolio that needs only one cell (for example a corner) still needs the first sort on the full cross-section; only the second sort is restricted to that first bucket.

**How to implement:**
1. At each date, compute the first-signal buckets on the eligible names (Topic 1).
2. For a dependent sort, take the names of the first bucket you need and compute the second-signal buckets on those names only. For an independent sort, compute the second-signal buckets on all eligible names.
3. Select the cell, weight its names as the task says, and record the dates where the cell is empty.

**Double check:** Print, for a few dates, the size of the first bucket used and of the selected cell. In a dependent sort the cell holds about (first bucket size)/k names and is rarely empty; if many dates have an empty or very small cell, the second sort was run on the full cross-section (an independent sort): restrict it to the first bucket and rerun.

**Limitations and cautions:**
- Skipped (empty-cell) dates change turnover and any statistic over consecutive portfolios; follow the task's rule for them.
- A sort has four separate choices: whether it is conditional, the number of buckets in each dimension, the sample the breakpoints are computed on, and the weights. Take each from the task or the method it names. When the task leaves one open, state the assumption you made in the output notes and in your final message; no bucket count is the one correct answer in general.
