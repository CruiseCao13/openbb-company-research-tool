# Reconstruct gross returns directly from consecutive closes and cash per share.
x <- read.csv(commandArgs(trailingOnly=TRUE)[1], colClasses=c(cik="character"))
groups <- split(x, paste(x$cik,x$origin))
observed <- lapply(groups, function(z) {
  stopifnot(nrow(z)==22,all(diff(as.Date(z$day))>0),length(unique(z$arm))==1)
  growth <- (z$close[-1]+z$dividend[-1])/head(z$close,-1)
  stock <- prod(growth)-1
  stopifnot(all(is.finite(growth)),all(abs(stock-z$target)<1e-10))
  data.frame(day=z$origin[1],arm=z$arm[1],stock=stock)
})
a <- do.call(rbind,observed)
b <- with(a,tapply(stock,list(day,arm),mean))
delta <- b[,"selected"]-b[,"control"]
stopifnot(sum(!is.na(delta))>=3)
cat(nrow(a),format(mean(delta,na.rm=TRUE),digits=16),"\n")
