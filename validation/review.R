# Independent base-R arithmetic for the new annual valuation and forecast panel.
# Usage: Rscript --vanilla validation/review.R PRIVATE_CSV_DIRECTORY
# Market observations, assumptions and random shocks are shared, not inferred.
args <- commandArgs(trailingOnly=TRUE)
stopifnot(length(args)==1L)
read <- function(name) read.csv(file.path(args[1], paste0(name, ".csv")),
                                 na.strings="NA", stringsAsFactors=FALSE)
est <- read("estimates")
err <- read("errors")
d <- read("statements")
m <- read("market")
names(m) <- tolower(names(m))
sc <- read("scenarios")
risk <- read("risk")
shocks <- read("shocks")$shock
tot <- read("summary")
mae <- read("mae")
stopifnot(nrow(est)==tot$origins, length(unique(est$cik))==tot$issuers,
          nrow(err)==nrow(est), !anyDuplicated(est$idx), !anyDuplicated(err$idx),
          setequal(est$idx,err$idx), !anyDuplicated(sc[c("idx","path","scenario")]),
          all(est$action=="NO_ACTION"), all(est$execution_allowed=="False"),
          length(shocks)==4096L, all(abs(shocks)<=1), all(est$forecast_years==2))
for (nm in c("available_from","censor_from","fiscal_start","fiscal_end"))
    d[[nm]] <- as.Date(d[[nm]])
d <- d[order(d$cik,d$fiscal_end),]
worst <- 0
same <- function(x, y, label, tolerance=1e-9) {
    if (!length(x) || length(x)!=length(y) || any(is.na(x)!=is.na(y)))
        stop("shape/missingness: ", label)
    ok <- !is.na(x)
    if (!any(ok)) return(invisible())
    rel <- abs(x[ok]-y[ok]) / pmax(1,abs(x[ok]),abs(y[ok]))
    if (any(!is.finite(rel)) || max(rel)>tolerance)
        stop("mismatch in ",label,", normalized deviation ",max(rel))
    worst <<- max(worst,rel)
}
# Discount each flow individually, then add the Gordon perpetuity.
value <- function(cash,g,k,t) {
    pv <- 0
    for (yr in 1:5) {
        cash <- cash*(1+g)
        pv <- pv + cash/(1+k)^yr
    }
    tv <- cash*(1+t)/(k-t)/(1+k)^5
    list(total=pv+tv, fraction=tv/(pv+tv))
}
labels <- c("revenue","operating_income","cfo","capex","margin")
pairs <- matrix(NA_real_, nrow(est), 2, dimnames=list(NULL,c("model","flat")))
losses <- array(NA_real_, c(nrow(est),2,length(labels)), dimnames=list(NULL,NULL,labels))
count <- c(OLS=0, ES=0, forecasts=0, scenarios=0, rejected=0, fcfe=0, fcff=0, roots=0, intervals=0)
for (i in seq_len(nrow(est))) {
    r <- est[i,]
    e <- err[err$idx==r$idx,]
    day <- as.Date(r$day)
    firm <- d[d$cik==r$cik,]
    past <- firm[firm$available_from<=day & (is.na(firm$censor_from) | day<firm$censor_from),]
    # Take no more than three specifically consecutive reporting intervals.
    h <- tail(past,1)
    while (nrow(h)<3L) {
        prev <- past[past$fiscal_end==h$fiscal_start[1]-1,]
        if (nrow(prev)!=1L) break
        h <- rbind(prev,h)
    }
    a <- tail(h,1)
    stopifnot(nrow(a)==1L, a$accession==r$accession,
              paste(h$accession,collapse="|")==r$history_accessions,
              a$fiscal_end==as.Date(r$fiscal_end), a$available_from==as.Date(r$available_from))
    proxy <- a$cfo-a$capex
    cap <- r$price*a$shares
    same(c(proxy,proxy,cap,a$shares),c(r$cash_proxy,r$cash_flat,r$market_cap,r$share_count),"origin")
    # OLS slope and annualized risk-free proxy from 253 preceding sessions.
    w <- m[m$idx==r$idx,]
    stopifnot(nrow(w)==253L, all(diff(as.Date(w$day))>0), max(as.Date(w$day))<day)
    ke <- NA_real_
    if (all(is.finite(w$price)) && all(w$price>0)) {
        ret <- diff(w$price)/head(w$price,-1)
        # Exact worst 5% mass, including fractional boundary observations.
        ordered <- sort(-ret,decreasing=TRUE)
        mass <- length(ret)*.05
        weights <- pmin(1,pmax(0,mass+1-seq_along(ret)))
        v <- risk[risk$idx==r$idx,]
        same(c(ordered[floor(mass)+1],weighted.mean(ordered,weights)),c(v$var95,v$es95),"risk")
        count["ES"] <- count["ES"]+1
        if (all(is.finite(w$factor)) && all(is.finite(w$rf))) {
            beta <- unname(coef(lm(I(ret-w$rf[-1]) ~ I(w$factor[-1])))[2])
            rf <- prod(1+tail(w$rf,63))^4-1
            ke <- rf+.05*beta
            same(c(beta,rf),c(r$beta,r$annual_rf),"market")
            count["OLS"] <- count["OLS"]+1
        }
    }
    same(ke,r$equity_cost,"equity cost")
    growth <- NA_real_
    if (nrow(h)>=2 && isTRUE(all(h$revenue>0))) {
        trend <- median(diff(h$revenue)/head(h$revenue,-1))
        growth <- min(.15,max(-.10,trend))
        same(trend,r$raw_revenue_growth,"raw trend")
    }
    same(growth,r$growth,"bounded trend")
    cashEquity <- proxy + a$net_borrowing
    cashFirm <- tax <- kd <- kw <- NA_real_
    if (isTRUE(a$pretax>0 && a$tax>=0 && a$tax<=a$pretax)) {
        tax <- a$tax/a$pretax
        cashFirm <- proxy+a$interest*(1-tax)
        if (is.finite(cashFirm) && nrow(h)>1 && all(is.finite(tail(h$gross_debt,2)))) {
            avg <- mean(tail(h$gross_debt,2))
            kd <- if (avg==0 && a$interest==0) 0 else a$interest/avg
            kw <- a$gross_debt/(cap+a$gross_debt)
        }
    }
    wacc <- function(rate) (cap*rate+a$gross_debt*kd*(1-tax))/(cap+a$gross_debt)
    same(c(cashFirm,cashEquity,tax,kd,kw,wacc(ke)),c(r$fcff,r$fcfe,r$effective_tax,r$debt_cost,r$debt_weight,r$wacc),"capital")
    for (path in c("fcfe","fcff")) {
        firmPath <- path=="fcff"
        delta <- if (firmPath) a$cash-a$gross_debt else 0
        cf <- if (firmPath) cashFirm else cashEquity
        rate <- function(z) if (firmPath) wacc(ke-.01*z) else ke-.01*z
        cases <- sc[sc$idx==i & sc$path==path,]
        active <- all(is.finite(c(growth,cf,rate(0),delta))) && cf>0
        stopifnot(nrow(cases)==if (active) 3L else 0L)
        base <- implied <- NA_real_
        interval <- rep(NA_real_,3L)
        scenario_value <- function(z) value(cf,growth+.03*z,rate(z),.02+.005*z)
        if (active) {
            for (k in seq_len(3)) {
                case <- cases[k,]
                z <- match(case$scenario,c("bear","base","bull"))-2
                t <- .02+.005*z
                if (rate(z)<=t || rate(z)>1) {
                    stopifnot(case$status=="inadmissible",is.na(case$per_share))
                    count["rejected"] <- count["rejected"]+1
                    next
                }
                q <- scenario_value(z)
                equity <- q$total+delta
                same(c(q$total,q$fraction,equity,equity/a$shares,growth+.03*z,t,rate(z)),
                     c(case$present_value,case$terminal_fraction,case$equity,case$per_share,case$growth,case$terminal,case$rate),"DCF")
                stopifnot(case$status=="priced")
                count["scenarios"] <- count["scenarios"]+1
                if (z==0) {
                    count[path] <- count[path]+1
                    base <- equity/a$shares
                    target <- cap-delta
                    same(target,r[[paste0(path,"_reverse_target")]],"reverse target")
                    gap <- function(g) value(cf,g,rate(0),.02)$total-target
                    if (target>0 && gap(-.99)*gap(3)<=0) {
                        implied <- uniroot(gap,c(-.99,3),tol=1e-13)$root
                        count["roots"] <- count["roots"]+1
                    }
                }
            }
            if (all(cases$status=="priced")) {
                vals <- (scenario_value(shocks)$total+delta)/a$shares
                interval <- quantile(vals,c(.05,.50,.95),type=7,names=FALSE)
                count["intervals"] <- count["intervals"]+1
            }
        }
        same(c(base,implied),c(r[[paste0(path,"_per_share")]],r[[paste0("implied_growth_",path)]]),"price and inverse")
        same(interval,as.numeric(r[paste0(path,c("_p05","_p50","_p95"))]),"scenario quantiles")
    }
    canForecast <- is.finite(growth) && all(complete.cases(h[c("operating_income","cfo","capex")]))
    if (!canForecast) {
        stopifnot(is.na(r$cash_forecast), e$status=="no_forecast")
        next
    }
    count["forecasts"] <- count["forecasts"]+1
    rates <- c(median(h$operating_income/h$revenue),
               median((h$cfo-h$operating_income)/h$revenue),median(h$capex/h$revenue))
    sales <- a$revenue*(1+growth)^2
    predicted <- c(sales,sales*rates[1],sales*sum(rates[1:2]),sales*rates[3],rates[1])
    flat <- c(a$revenue,a$operating_income,a$cfo,a$capex,a$operating_income/a$revenue)
    predCash <- predicted[3]-predicted[4]
    same(c(predicted,predCash),c(r$revenue_forecast,r$operating_income_forecast,r$cfo_forecast,
         r$capex_forecast,r$median_operating_margin,r$cash_forecast),"forecast")
    # Only after forecasting select the first complete year beginning after FY+1.
    target <- firm[as.integer(firm$fiscal_start-a$fiscal_end) %in% 365:372,]
    if (nrow(target)!=1L) {
        stopifnot(e$status=="missing_or_ambiguous_full_year")
        next
    }
    stopifnot(target$accession==e$target_accession, day<target$fiscal_start,
              target$fiscal_end<target$available_from, target$available_from<as.Date("2022-01-01"))
    observed <- c(target$revenue,target$operating_income,target$cfo,target$capex,
                  target$operating_income/target$revenue)
    for (k in 1:5) {
        suffix <- if (k==5L) "" else "_usd"
        keys <- paste0(labels[k],c("_model","_flat"),"_error",suffix)
        gap <- c(predicted[k],flat[k])-observed[k]
        losses[i,,k] <- abs(gap)
        same(gap,as.numeric(e[keys]),"driver errors")
    }
    actual <- observed[3]-observed[4]
    if (!is.finite(actual)) {
        stopifnot(e$status=="incomplete_target")
        next
    }
    stopifnot(e$status=="paired")
    gap <- c(predCash,proxy)-actual
    pairs[i,] <- abs(gap)/proxy
    same(c(actual,gap,pairs[i,]),c(e$observed_cash,e$model_error_usd,e$flat_error_usd,
          e$model_scaled_abs,e$flat_scaled_abs),"cash error")
}
for (k in seq_along(labels)) {
    ref <- mae[mae$field==labels[k],]
    same(c(sum(complete.cases(losses[,,k])),colMeans(losses[,,k],na.rm=TRUE)),
         c(ref$pairs,ref$model_mae,ref$flat_mae),"driver means")
}
sel <- complete.cases(pairs)
delta <- pairs[sel,2]-pairs[sel,1]
same(c(sum(sel),sum(delta>0),colMeans(pairs[sel,])),
     c(tot$paired_cash_forecasts,tot$model_lower_error_count,tot$model_mae_over_start_cash,
       tot$flat_mae_over_start_cash),"paired means")
stopifnot(count["ES"]==nrow(risk), count["scenarios"]+count["rejected"]==nrow(sc))
# Same-day hypothetical equal weights. Tail-loss excess integral is algebraically
# independent of the floor/remainder implementation in the canonical Python core.
joint <- read("joint")
for (j in seq_len(nrow(joint))) {
    group <- est$idx[est$day==joint$day[j] & est$idx %in% risk$idx]
    samples <- sapply(group, function(idx) {
        price <- m$price[m$idx==idx]
        -diff(price)/head(price,-1)
    })
    es <- function(x) {
        boundary <- unname(quantile(x,.95,type=1))
        boundary+mean(pmax(0,x-boundary))/.05
    }
    pooled <- es(rowMeans(samples))
    bound <- mean(apply(samples,2,es))
    stopifnot(pooled<=bound+1e-12)
    same(c(length(group),pooled,bound),as.numeric(joint[j,c("n","joint","bound")]),"joint ES")
}
if (file.exists(file.path(args[1],"concentration.csv"))) {
    expected <- read("concentration")
    blocks <- split(delta,est$cik[sel])
    # Shared issuer index draws. Weight all observations in each selected
    # cluster including when a cluster is sampled more than once.
    draws <- as.matrix(read("issuer_draws"))
    stopifnot(nrow(draws)==10000L,ncol(draws)==length(blocks))
    loo <- sapply(seq_along(blocks),function(j) mean(unlist(blocks[-j])))
    boot <- apply(draws,1,function(draw) mean(unlist(blocks[draw])))
    bounds <- quantile(boot,c(.025,.975),type=7)
    same(c(length(blocks),mean(delta),mean(sapply(blocks,mean)),mean(head(sort(delta),-2)),
           range(loo),bounds),
         c(expected$issuers,expected$mean_scaled_gain,expected$equal_issuer_gain,
           expected$gain_excluding_two_largest_gains,expected$leave_one_issuer_out_range_low,
           expected$leave_one_issuer_out_range_high,expected$issuer_resample_p025_p975_low,
           expected$issuer_resample_p025_p975_high),"issuer clusters")
    same(c(colMeans(pairs[sel,]*est$cash_proxy[sel]),apply(pairs[sel,],2,median)),
         c(expected$model_mae_usd,expected$flat_mae_usd,expected$model_median_scaled,
           expected$flat_median_scaled),"USD and median errors")
    stress <- read("sensitivity")
    for (path in c("fcff","fcfe")) {
        expected <- stress[stress$path==path,]
        obs <- est[!is.na(est[[paste0(path,"_per_share")]]),]
        main <- sc[sc$scenario=="base" & sc$path==path & sc$status=="priced",]
        hurdle <- if (path=="fcff") obs$wacc else obs$equity_cost
        adjust <- if (path=="fcff") obs$cash-obs$gross_debt else 0
        base <- obs[[paste0(path,"_per_share")]]
        same(c(median(main$terminal_fraction),min(hurdle-.02)*1e4),
             c(expected$median_terminal_fraction,expected$minimum_discount_spread_bp),"terminal spread")
        for (direction in c("down","up")) {
            rate <- hurdle+if (direction=="down") -.01 else .01
            valid <- rate>.02 & rate<=1 & base>0
            level <- (value(obs[[path]],obs$growth,rate,.02)$total+adjust)/obs$share_count
            move <- (level/base-1)[valid]
            keys <- paste0(direction,"_100bp.",c("n","excluded","median_move","max_abs_move"))
            same(c(sum(valid),sum(!valid),median(move),max(abs(move))),as.numeric(expected[keys]),"100 bp shock")
        }
    }
    cat("issuer_resamples",nrow(draws),"clusters",length(blocks),"gain_quantiles",bounds,
        "leave_one_out_range",range(loo),"\n")
}
cat("joint_ES_and_bound_windows",nrow(joint),"\n")
cat(R.version.string,"\n")
cat("origins",nrow(est),"issuers",tot$issuers,"paired",sum(sel),"lower_error",sum(delta>0),"\n")
cat(paste(names(count),count,collapse=" "), "\n")
cat("mean_scaled_errors",format(colMeans(pairs[sel,]),digits=10),"\n")
cat("median_scaled_errors",format(apply(pairs[sel,],2,median),digits=10),"\n")
cat("mean_gain",mean(delta),"equal_issuer_gain",mean(tapply(delta,est$cik[sel],mean)),
    "excluding_two_largest",mean(head(sort(delta),-2)),"\n")
cat("maximum_normalized_deviation",format(worst,digits=9),"tolerance",1e-9,"\n")
