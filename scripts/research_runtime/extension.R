# Independent replay of the additional books, conditional cash ratios and ES.
options(digits=16)
args <- commandArgs(trailingOnly=TRUE)
load_table <- function(s) read.csv(file.path(args[1],paste0(s,".csv")),na.strings=c("","NA"))
same <- function(x,y,tol=1e-10) {
  stopifnot(length(x)==length(y),all(is.finite(x)),all(is.finite(y)),
            all(abs(x-y)<=tol*pmax(1,abs(y))))
}
emit <- function(k,v) cat(k,"=",v,"\n",sep="")
r <- load_table("risk")
groups <- split(r,r$group)
for (g in groups) {
  stopifnot(nrow(g)==126)
  losses <- sort(-g$ret,decreasing=TRUE)
  same((sum(losses[1:6])+.3*losses[7])/6.3,g$es[1])
}
emit("histories",length(groups))
v <- load_table("estimates")
n <- 0
for (path in c("fcff","fcfe")) {
  x <- v[is.finite(v[[paste0(path,"_per_share")]]),]
  if (!nrow(x)) next
  k <- x$equity_cost
  adj <- rep(0,nrow(x))
  if (path=="fcff") {
    k <- (k*x$market_cap+x$debt_cost*(1-x$effective_tax)*x$gross_debt)/(x$market_cap+x$gross_debt)
    same(k,x$wacc)
    adj <- x$cash-x$gross_debt
  }
  value <- rep(0,nrow(x))
  cf <- x[[path]]
  for (j in 1:5) {
    cf <- cf*(1+x$growth)
    value <- value+cf/(1+k)^j
  }
  value <- value+cf*1.02/(k-.02)/(1+k)^5
  same((value+adj)/x$share_count,x[[paste0(path,"_per_share")]])
  n <- n+nrow(x)
}
emit("discounted",n)
p <- load_table("paths")
a <- read.csv(args[2])
b <- load_table("outcomes")
g <- split(p,paste(p$cik,p$origin))
stopifnot(length(g)==nrow(b),nrow(a)==6*length(g))
miss <- 0
for (j in seq_len(nrow(a))) {
  t <- a[j,]
  x <- g[[paste(t$cik,t$day)]]
  stopifnot(nrow(x)==21,all(diff(as.Date(x$day))>0),tail(x$day,1)==t$end)
  book <- c(t$stock_weight,t$market_weight,1-t$cost-t$stock_weight-t$market_weight)
  worst <- 0
  for (i in 1:21) {
    worst <- max(worst,-book[1]*x$stock[i]/sum(book))
    book <- book*(1+c(x$stock[i],x$market[i],x$cash[i]))
  }
  same(sum(book)-1,t$net)
  same(worst,t$worst_contribution)
  same((t$loss_probability-(t$net<0))^2,t$brier)
  if (t$action=="hold" && !as.logical(t$hard) && worst>.005) miss <- miss+1
}
cash <- read.csv(args[3])
same((cash$cash-cash$close)*10000/cash$close,cash$conditional_basis_points)
emit("cash_checks",nrow(cash))
emit("actions",nrow(a))
emit("missed_holds",miss)
emit("observed",nrow(b))
same((b$frequency-(b$stock<0))^2,b$brier)
emit("stock_brier",mean((b$frequency-(b$stock<0))^2))
emit("status","VERIFIED")
