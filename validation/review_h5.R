# Verify fixed, paired forecasts only. No training or release of row-level data.
# Usage: Rscript --vanilla review_h5.R paired.csv reference.csv
# Use - for the first argument to stream private paired rows through stdin.
args <- commandArgs(trailingOnly = TRUE)
stopifnot(length(args) == 2L)
x <- read.csv(if (args[1] == "-") file("stdin") else args[1])
ref <- read.csv(args[2])
stopifnot(nrow(ref) == 1L, nrow(x) > 0L, all(complete.cases(x)))
stopifnot(all(is.finite(x$loss)), all(x$h5_base >= 0 & x$h5_base <= 1),
          all(x$h5_plus >= 0 & x$h5_plus <= 1))
event <- as.numeric(x$loss > 0.02)
base <- (event - x$h5_base)^2
plus <- (event - x$h5_plus)^2
day <- as.Date(x$day)
stopifnot(!anyNA(day))
month <- as.integer(format(day, "%Y")) * 12L + as.integer(format(day, "%m"))
delta <- tapply(base - plus, month, mean)
n <- length(delta)
stopifnot(n >= 12L)

# Calendar distance preserves gaps. The Bartlett kernel is zero beyond lag 6.
index <- as.integer(names(delta))
weight <- pmax(1 - abs(outer(index, index, "-")) / 7, 0)
centered <- delta - mean(delta)
se <- sqrt(drop(crossprod(centered, weight %*% centered))) / n
stopifnot(is.finite(se), se > 0)
ci <- mean(delta) + qnorm(c(0.025, 0.975)) * se
p <- 2 * pnorm(-abs(mean(delta) / se))
actual <- c(n = nrow(x), months = n, event_count = sum(event),
            observed_frequency = mean(event), baseline_brier = mean(base),
            enhanced_brier = mean(plus), pooled_brier_reduction = mean(base - plus),
            equal_month_brier_reduction = mean(delta), months_improved = sum(delta > 0),
            lo = ci[1], hi = ci[2], p = p)
stopifnot(setequal(names(ref), names(actual)))
err <- max(abs(actual - as.numeric(ref[1, names(actual)])))
stopifnot(is.finite(err), err < 1e-12)
cat(R.version.string, "\n")
cat(sprintf("PASS, %d aggregates, max absolute difference %.3g\n", length(actual), err))
for (k in names(actual)) cat(sprintf("%s %.15g\n", k, actual[[k]]))
