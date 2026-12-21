# Independent base R reference. Inputs are source columns and common scenario draws.
setwd(commandArgs(trailingOnly=TRUE)[1])
symbols <- c("AAPL","MSFT","NVDA")
ans <- c()
series <- list()
for (ticker in symbols) {
  z <- read.csv(paste0(ticker,".csv"))
  n <- nrow(z)
  stopifnot(n==1258, !is.unsorted(z$date, strictly=TRUE))
  r <- (z$close[-1]+z$dividend[-1])/z$close[-n]-1
  series[[ticker]] <- r
  path <- c(1, exp(cumsum(log1p(r))))
  loss <- -r
  threshold <- unname(quantile(loss, .95, type=1))
  # Expected shortfall via positive excess above empirical threshold
  vals <- c(total=tail(path,1)-1, mean_daily=mean(r), variance_daily=var(r),
            volatility=sd(r)*sqrt(252), sharpe=mean(r)*sqrt(252)/sd(r),
            sortino=mean(r)*sqrt(252)/sqrt(mean(pmin(0,r)^2)),
            max_drawdown=min(path/cummax(path)-1), var95=threshold,
            es95=threshold+mean(pmax(loss-threshold,0))/.05)
  ans[paste(ticker,names(vals),sep=".")] <- vals
}
m <- do.call(cbind,series)
for (i in symbols) for (j in symbols) {
  ans[paste("annual_covariance",i,j,sep=".")] <- cov(m[,i],m[,j])*252
  ans[paste("correlation",i,j,sep=".")] <- cor(m[,i],m[,j])
}
# USD millions transcribed independently from the annual statement
tax <- 19651/107787
fcff <- (118548-44477+2935*(1-tax))*1e6
pv <- function(g,k,t) {
  flows <- fcff
  value <- 0
  for (i in 1:5) {
    flows <- flows*(1+g)
    value <- value+flows/(1+k)^i
  }
  value+flows*(1+t)/(k-t)/(1+k)^5
}
ans["central_ev"] <- pv(.07,.095*.9+.05*(1-tax)*.1,.025)
z <- read.csv("draws.csv")
stopifnot(nrow(z)==20000,all(z$k>z$t))
ev <- pv(z$g,z$k,z$t)
stopifnot(max(abs(ev/z$ev-1)) < 1e-10)
ans[c("p05","p50","p95")] <- quantile(ev,c(.05,.5,.95))
write.csv(data.frame(key=names(ans), value=unname(ans)), "reference.csv", row.names=FALSE)
print(R.version.string)
