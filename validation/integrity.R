# Recompute both pooled and equally weighted month comparisons from public MSEs.
ref <- read.csv(commandArgs(trailingOnly = TRUE)[1])
obs <- read.csv("research/panel/integrity/evidence/mse_monthly.csv")
stopifnot(nrow(ref) == 6, !anyDuplicated(ref$name))
for (i in seq_len(nrow(ref))) {
  r <- ref[i, ]
  x <- obs[obs$group_name == r$name, ]
  stopifnot(nrow(x) == r$months, sum(x$n) == r$n, !anyDuplicated(x$day))
  gain <- 1 - sum(x$n * x$plus) / sum(x$n * x$baseline)
  y <- x$baseline - x$plus
  m <- mean(y)
  t <- as.Date(x$day)
  id <- as.numeric(format(t, "%Y")) * 12 + as.numeric(format(t, "%m"))
  errors <- y - m
  variance <- sum(errors^2)
  for (lag in 1:6) {
    prior <- match(id - lag, id)
    variance <- variance + 2 * (1 - lag / 7) * sum(errors * errors[prior], na.rm = TRUE)
  }
  se <- sqrt(variance) / nrow(x)
  ci <- m + qnorm(c(.025, .975)) * se
  p <- 2 * pnorm(-abs(m / se))
  stopifnot(max(abs(c(gain, m, ci, p) - c(r$gain, r$delta, r$lo, r$hi, r$p))) < 1e-9)
  cat(sprintf("Verified H5 %s, %d origins, %d months, MSE gain %.8f\n", r$name, r$n, r$months, gain))
}
