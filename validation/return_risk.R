# Independent reference using adjacent amounts, not the Python share ledger.
args <- commandArgs(trailingOnly = TRUE)
periods <- as.integer(args[1])
rf <- as.numeric(args[2])
target <- as.numeric(args[3])
conf <- as.numeric(args[4])
x <- read.csv(file("stdin"))
stopifnot(nrow(x) >= 3, all(x$close > 0), all(x$split_ratio > 0))
gross <- (x$close[-1] + x$dividend[-1]) * x$split_ratio[-1] / head(x$close, -1)
r <- gross - 1
levels <- c(1, cumprod(gross))
loss <- sort(-r, decreasing = TRUE)
# Integrate the empirical quantile function over the tail interval.
mass <- (1 - conf) * length(r)
weights <- pmax(0, pmin(1, mass - seq_along(loss) + 1))
e <- r - ((1 + rf)^(1/periods) - 1)
d <- r - ((1 + target)^(1/periods) - 1)
out <- c(total_return = prod(gross) - 1,
         annualized_return = prod(gross)^(periods / length(r)) - 1,
         volatility = sd(r) * sqrt(periods),
         max_drawdown = min(levels / cummax(levels) - 1),
         sharpe = mean(e) / sd(e) * sqrt(periods),
         sortino = mean(d) / sqrt(mean(pmin(0, d)^2)) * sqrt(periods),
         var = unname(quantile(-r, probs = conf, type = 1)),
         expected_shortfall = sum(weights * loss) / mass)
for (key in names(out)) cat(key, sprintf("%.17g", out[[key]]), "\n")
