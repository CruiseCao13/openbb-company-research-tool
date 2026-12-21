# Ex-ante audit of sealed historical two-sleeve records only. No outcome inputs.
# Rscript --vanilla validation/review_ledger.R PRIVATE_CSV_DIRECTORY
args <- commandArgs(trailingOnly=TRUE)
stopifnot(length(args)==1L)
load_csv <- function(name) read.csv(file.path(args[1],paste0(name,".csv")),stringsAsFactors=FALSE)
cfg <- load_csv("inputs")
histories <- load_csv("returns")
blocks <- load_csv("blocks")
rows <- load_csv("actions")
limits <- load_csv("limits")
actions <- c("buy","hold","reduce","sell","wait","market")
stopifnot(nrow(cfg)>0, !anyDuplicated(cfg$idx),
          nrow(rows)==6*nrow(cfg), nrow(histories)==126*nrow(cfg),
          nrow(blocks)==6*nrow(cfg), nrow(limits)==20*nrow(rows))
tol <- 1e-11
worst <- 0
same <- function(x,y,label) {
    stopifnot(length(x)==length(y),length(x)>0,all(is.finite(x)),all(is.finite(y)))
    dev <- max(abs(x-y))
    if (dev>tol) stop("disagreement in ",label," at record ",i,", deviation=",dev)
    worst <<- max(worst,dev)
}
# The excess-loss form handles ties and the fractional empirical boundary.
es <- function(changes) {
    loss <- -changes
    cut <- unname(quantile(loss,.95,type=1))
    cut + 20*mean(pmax(loss-cut,0))
}
sleeves <- c("stock","market")
costed <- hard <- reserve <- 0L
for (i in cfg$idx) {
    b <- cfg[cfg$idx==i,]
    daily <- histories[histories$idx==i,]
    s <- blocks[blocks$idx==i,]
    a <- rows[rows$idx==i,]
    stopifnot(nrow(daily)==126, all(diff(as.Date(daily$day))>0),
              tail(daily$day,1)==b$observed, b$observed<b$decision,
              identical(s$j,1:6), nrow(a)==6, setequal(a$action,actions))
    x <- as.matrix(daily[sleeves])
    # Re-form six 21-session blocks. The file supplies the cash return per
    # block directly. Equal probability weights are assumptions, not forecasts.
    reformed <- apply(x,2,function(v) {
        exp(colSums(matrix(log1p(v),nrow=21)))-1
    })
    same(reformed,as.matrix(s[sleeves]),"21-session returns")
    same(c(s$p,s$saved_p),rep(1/6,12),"scenario weights")
    units <- apply(x,2,es)
    initial <- c(b$initial_stock,b$initial_market)
    shock <- rbind(c(b$gap_stock,b$gap_market),c(b$illiquidity_stock,b$illiquidity_market))
    caps <- c(min(.25,b$max_weight_stock),b$max_weight_market)
    es_caps <- c(min(.005,b$max_es_contribution_stock),b$max_es_contribution_market)
    means <- setNames(numeric(6),actions)
    for (act in actions) {
        r <- a[a$action==act,]
        delta <- switch(act, buy=c(b$add_weight,0), market=c(0,b$add_weight),
            reduce=c(-initial[1]*b$reduce_fraction,0), sell=c(-initial[1],0),c(0,0))
        weights <- initial+delta
        ticket <- abs(delta)*b$one_way_bps*1e-4
        fee <- sum(ticket)
        cash <- 1-sum(weights)-fee
        stopifnot(cash>=0)
        post <- weights/(1-fee)
        costed <- costed+as.integer(fee>0)
        same(c(weights,post,fee,cash,sum(abs(delta))),
             c(r$stock,r$market,r$post_stock,r$post_market,r$cost,r$cash,r$turnover),"funding")
        net <- as.numeric(reformed %*% weights)+cash*s$cash-fee
        same(net,s[[paste0("net_",act)]],"action return")
        mu <- mean(net)
        means[act] <- mu
        radius <- b$probability_radius*diff(range(net))
        same(c(mu,mean(log1p(net)),mean(net<0),mean(pmax(-net,0)),max(-net,0),
               sqrt(mean((net-mu)^2)),max(min(net),mu-radius),min(max(net),mu+radius)),
             c(r$expected_return,r$expected_log_utility,r$assumed_loss_mass,
               r$mean_loss_below_principal,r$worst_loss,r$scenario_sd,r$lower,r$upper),"utility/loss")
        joint <- es(as.vector(x %*% post))
        bound <- sum(units*post)
        stopifnot(joint<=bound+tol)
        all_joint <- fee+max(0,es(as.vector(x %*% weights)))
        all_bound <- fee+sum(units*weights)
        same(c(joint,bound,all_joint,all_bound),
             c(r$post_joint_es,r$post_bound_es,r$all_joint_es,r$all_bound_es),"ES")
        # Reconstruct per-constraint usage, hard limits, reserve limits and scale.
        nav <- b$nav_usd*(1-fee)
        post_dd <- 1-(1-b$current_drawdown)*(1-fee)
        stress <- pmax(as.vector(-shock %*% post),0)
        stress_limit <- rep(b$max_stress_loss,2)
        peak <- max(stress,bound)
        post_use <- c(rep(sum(post),3),max(0,joint),bound,peak,peak,post,units*post,stress)
        post_limit <- c(1,b$max_gross,max(0,1-(b$cash_reserve_usd+b$obligations_usd)/nav),
              b$max_joint_es,b$max_bound_es,min(1,max(0,(b$loss_capacity_usd-b$nav_usd*fee)/nav)),
              max(0,(b$max_drawdown-post_dd)/(1-post_dd)),caps,es_caps,stress_limit)
        tags <- c("unlevered","gross","cash_floor","joint_es","bound_es","loss_capacity","drawdown_headroom",
                  paste0("weight:",sleeves),paste0("es_contribution:",sleeves),"stress:gap","stress:illiquidity")
        all_use <- c(all_joint,all_bound,ticket+units*weights,fee+stress*(1-fee))
        all_limit <- c(b$max_joint_es,b$max_bound_es,es_caps,stress_limit)
        all_tags <- c("joint_es","bound_es",paste0("contribution:",sleeves),"stress:gap","stress:illiquidity")
        keys <- c(paste0("post_cost:",tags),paste0("all_in:",all_tags),"participation:stock")
        usage <- c(post_use,all_use,abs(delta[1])*b$nav_usd/b$volume)
        cap <- c(post_limit,all_limit,b$participation_cap)
        reserved <- c(c(post_limit,all_limit)*(1-b$uncertainty_margin),b$participation_cap)
        saved <- limits[limits$idx==i & limits$action==act,]
        stopifnot(nrow(saved)==length(keys),setequal(saved$label,keys))
        saved <- saved[match(keys,saved$label),]
        same(c(usage,cap,reserved),c(saved$used,saved$limit,saved$reserved_limit),"budget map")
        active <- which(post_use>0)
        scale <- min(1,reserved[active]/post_use[active])
        h <- sum(usage>cap)
        v <- sum(usage<=cap & usage>reserved)
        same(c(scale,h,v,length(usage)),c(r$budget_scale_ceiling,r$hard_breaches,
             r$reserve_breaches,r$checked),"limits")
        hard <- hard+h
        reserve <- reserve+v
    }
    gap <- means["market"]-means[a$action]
    same(c(gap,pmax(0,gap),means["wait"]-means[a$action]),
         c(a$market_gap,a$opportunity_cost,a$loss_vs_wait),"relative decisions")
}
cat(R.version.string,"\n")
cat("Ex ante only. Cash block returns shared. No realized outcomes.\n")
cat("records",nrow(cfg),"actions",nrow(rows),"positive_cost_actions",costed,
    "block_action_returns",6*nrow(rows),"\n")
cat("utility_and_assumed_loss_mass",nrow(rows),"daily_joint_ES_and_bound",nrow(rows),
    "budget_rows",nrow(limits),"hard_breaches",hard,"reserve_only_breaches",reserve,"\n")
cat("actions_with_hard_breaches",sum(rows$hard_breaches>0),
    "by_action",paste(names(table(rows$action[rows$hard_breaches>0])),
           as.integer(table(rows$action[rows$hard_breaches>0])),collapse=" "),"\n")
cat("maximum_absolute_difference",format(worst,digits=8),"tolerance",tol,"\n")
