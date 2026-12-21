# Compare cutoffs directly with the two preceding session boundaries.
x <- read.csv(file("stdin"), stringsAsFactors = FALSE)
d <- as.Date(x$cutoff)
labels <- ifelse(x$unresolved == 1, "unknown",
          ifelse(is.na(d), "none",
          ifelse(d < as.Date(x$previous), "earlier",
          ifelse(d < as.Date(x$anchor), "same", "later"))))
stopifnot(all(x$kind == labels))
x$low <- as.numeric(labels %in% c("earlier", "same"))
x$high <- x$low + (labels == "unknown")
for (window in c("actual", "placebo")) {
    z <- x[x$window == window, ]
    contrasts <- vapply(split(z, z$pair), function(g) {
        b <- as.logical(g$breach)
        stopifnot(sum(b) == 1, sum(!b) > 0)
        c(g$low[b] - mean(g$high[!b]), g$high[b] - mean(g$low[!b]))
    }, numeric(2))
    cat(sprintf("%.15f", rowMeans(contrasts)), "\n")
}
