# Base R reconstruction. All inputs and row-level outputs stay outside Git.
args <- commandArgs(trailingOnly=TRUE)
read_table <- function(name) {
  read.csv(file.path(args[1], paste0(name, ".csv")), na.strings=c("", "NA"),
           colClasses=c(cik="character"))
}
equal <- function(x,y,tol=1e-10) {
  stopifnot(length(x)==length(y), all(is.finite(x)), all(is.finite(y)),
            all(abs(x-y)<=tol*pmax(1,abs(y))))
}
emit <- function(k,v) cat(k,"=",v,"\n",sep="")
options(digits=16)
d <- read_table("drivers")
e <- read_table("errors")
for (k in c("cfo","capex","operating_income","revenue")) {
  d[[k]][!(d[[paste0(k,"_status")]] %in% c("reported","derived"))] <- NA
}
d <- d[order(d$fiscal_end),]
issuers <- split(d,d$cik)
for (j in seq_len(nrow(e))) {
  z <- e[j,]
  f <- issuers[[z$cik]]
  known <- f[f$available_from <= z$day,]
  stopifnot(tail(known$accession,1)==z$accession)
  x <- known[is.na(known$censor_from) | known$censor_from>z$day,]
  first <- nrow(x)
  while (first>max(1,nrow(x)-2) &&
         as.Date(x$fiscal_start[first])==as.Date(x$fiscal_end[first-1])+1) first <- first-1
  h <- x[first:nrow(x),]
  stopifnot(nrow(h)>=2,tail(h$accession,1)==z$accession)
  sales <- h$revenue
  g <- min(.15,max(-.10,median(diff(sales)/head(sales,-1))))
  margin <- median(h$operating_income/sales) + median((h$cfo-h$operating_income)/sales) -
            median(h$capex/sales)
  equal(tail(sales,1)*(1+g)^2*margin,z$cash_forecast)
  equal(tail(h$cfo-h$capex,1),z$cash_proxy)
  delta <- as.numeric(as.Date(f$fiscal_start)-as.Date(tail(h$fiscal_end,1)))
  target <- f[delta>=365 & delta<=372,]
  if (nrow(target)!=1) {
    stopifnot(z$status=="missing_or_ambiguous_full_year")
  } else {
    stopifnot(target$accession==z$target_accession,target$fiscal_start>z$day,
              target$available_from<"2022-01-01")
    if (!is.finite(target$cfo-target$capex) || target$capex<0) {
      stopifnot(z$status=="incomplete_target")
    } else {
      stopifnot(z$status=="paired")
      equal(target$cfo-target$capex,z$observed_cash)
    }
  }
}
p <- subset(e,status=="paired")
equal(abs(p$cash_forecast-p$observed_cash)/p$cash_proxy,p$model_scaled_abs)
equal(abs(p$cash_proxy-p$observed_cash)/p$cash_proxy,p$flat_scaled_abs)
gain <- p$flat_scaled_abs-p$model_scaled_abs
emit("forecasts",nrow(e))
emit("paired",nrow(p))
emit("cash_gain",mean(gain))
emit("issuer_gain",mean(tapply(gain,p$cik,mean)))

v <- read_table("valuation")
equal(v$annual_rf+v$beta*.05,v$equity_cost)
priced <- inverse <- 0
for (i in seq_len(nrow(v))) {
  row <- v[i,]
  for (claim in c("fcfe","fcff")) {
    val <- row[[paste0(claim,"_per_share")]]
    if (is.na(val)) next
    rate <- row$equity_cost
    bridge <- 0
    if (claim=="fcff") {
      rate <- (rate*row$market_cap + row$debt_cost*(1-row$effective_tax)*row$gross_debt) /
              (row$market_cap+row$gross_debt)
      equal(rate,row$wacc)
      bridge <- row$cash-row$gross_debt
    }
    pv <- function(g) {
      cf <- row[[claim]] * (1+g)^(1:5)
      cf[5] <- cf[5]+cf[5]*1.02/(rate-.02)
      sum(cf/(1+rate)^(1:5))
    }
    equal((pv(row$growth)+bridge)/row$share_count,val)
    priced <- priced+1
    gi <- row[[paste0("implied_growth_",claim)]]
    if (is.finite(gi)) {
      equal(pv(gi),row$price*row$share_count-bridge,1e-8)
      inverse <- inverse+1
    }
  }
}
emit("discounted_paths",priced)
emit("reverse",inverse)
r <- read.csv(file.path(args[1],"history.csv"))
histories <- split(r,r$group)
for (h in histories) {
  stopifnot(nrow(h)==126)
  q <- as.numeric(quantile(-h$ret,.95,type=1))
  equal(q,h$var[1])
  equal(q+mean(pmax(-h$ret-q,0))/.05,h$es[1])
}
emit("risk_windows",length(histories))

paths <- read_table("paths")
paths <- split(paths,paste(paths$cik,paths$origin))
actions <- read.csv(args[2],colClasses=c(cik="character"))
stopifnot(all(table(actions$cik,actions$day) %% 6==0),nrow(actions)==length(paths)*6)
for (i in seq_len(nrow(actions))) {
  a <- actions[i,]
  x <- paths[[paste(a$cik,a$day)]]
  stopifnot(nrow(x)==21,all(diff(as.Date(x$day))>0),tail(x$day,1)==a$end)
  book <- c(a$stock_weight,a$market_weight,1-a$stock_weight-a$market_weight-a$cost)
  worst <- 0
  for (j in 1:21) {
    worst <- max(worst,-x$stock[j]*book[1]/sum(book))
    book <- book*(1+c(x$stock[j],x$market[j],x$cash[j]))
  }
  equal(sum(book)-1,a$net)
  equal(worst,a$worst_contribution)
  equal((a$loss_probability-(a$net<0))^2,a$brier)
  stopifnot((worst>.005)==as.logical(a$miss))
}
emit("action_paths",nrow(actions))
emit("hold_misses",sum(actions$action=="hold" & !as.logical(actions$hard) & as.logical(actions$miss)))
pred <- read.csv(file.path(args[1],"pred.csv"))
for (k in setdiff(names(pred),c("day","loss"))) emit(k,mean((pred[[k]]-pred$loss)^2))
emit("R",as.character(getRversion()))
emit("status","VERIFIED")
