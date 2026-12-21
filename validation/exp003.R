# Independent USD cash-flow loop, with optional comparison of all private draws.
args <- commandArgs(trailingOnly=TRUE)
flows <- (118548 - 44477 + 2935*(1-19651/107787))*1e6
debt <- (2249+42688+6693)*1e6
liquid <- (18315+57228)*1e6
shares <- 7469e6
price <- function(g,k,t) {
  f <- flows
  v <- 0
  for (i in 1:5) {
    f <- f*(1+g)
    v <- v+f/(1+k)^i
  }
  (v + f*(1+t)/(k-t)/(1+k)^5 + liquid - debt)/shares
}
z <- read.csv(args[1])
stopifnot(nrow(z)>0,all(z$wacc>z$terminal))
err <- abs(price(z$growth,z$wacc,z$terminal)-z$unit)
stopifnot(all(is.finite(err)),max(err)<1e-8)
cat(nrow(z),"per-share valuations checked. Max absolute error",max(err),"USD\n")
