p <- commandArgs(trailingOnly=TRUE)[1]
x <- read.csv(file.path(p,"positions.csv"))
y <- read.csv(file.path(p,"results.csv"))
# Independent per-share formulation, allowing fractional vendor prices.
matches <- abs(x$value_usd/x$shares-x$close) <= 500/x$shares+.005+1e-10
k <- paste(x$q,x$cik)
n <- tapply(matches,k,length)
a <- tapply(matches,k,sum)
verdict <- ifelse(n<3,"insufficient",ifelse(a*2==n,"tie",ifelse(a*2>n,"support","reject")))
test <- verdict[paste(y$q,y$cik)]
test[is.na(test)] <- "insufficient"
stopifnot(all(test==y$status))
cat(sum(matches),"\n")
