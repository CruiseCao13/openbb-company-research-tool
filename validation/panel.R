# Independent calendar-time Bartlett HAC on public monthly slope aggregates.
# H6 contributes its published bootstrap p-value to the family adjustment.
ref <- read.csv(commandArgs(trailingOnly = TRUE)[1])
stopifnot(identical(ref$hypothesis, paste0("H", 1:6)))
p <- ref$raw_p
for (i in 1:5) {
  df <- read.csv(sprintf("research/panel/evidence/H%d_slopes.csv", i))
  stopifnot(nrow(df) == ref$months[i], all(df$n >= 30), !anyDuplicated(df$day))
  date <- as.Date(df$day)
  month <- as.numeric(format(date, "%Y")) * 12 + as.numeric(format(date, "%m"))
  lag <- if (i %in% c(3, 4)) 12 else 6
  avg <- mean(df$slope)
  u <- df$slope - avg
  K <- 1 - abs(outer(month, month, "-")) / (lag + 1)
  K[K < 0] <- 0
  se <- sqrt(as.numeric(t(u) %*% K %*% u)) / nrow(df)
  ci <- avg + qnorm(c(.025, .975)) * se
  p[i] <- 2 * pnorm(-abs(avg / se))
  stopifnot(max(abs(c(avg, ci, p[i]) - c(ref$effect[i], ref$lo[i], ref$hi[i], ref$raw_p[i]))) < 1e-10)
  cat(sprintf("H%d verified %d observed monthly slopes and HAC(%d)\n", i, nrow(df), lag))
}
stopifnot(max(abs(p.adjust(p, method = "holm") - ref$adjusted)) < 1e-10)
cat("Verified 5 slope summaries and 6 Holm-adjusted probabilities\n")
