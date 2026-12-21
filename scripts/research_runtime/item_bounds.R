# Bounds only for the missing 8-K item classifications in these risk sets.
x <- read.csv(commandArgs(trailingOnly=TRUE)[1])
delta <- vapply(split(x,x$pair),function(g) {
  hit <- as.integer(g$label=="results_item")
  possible <- hit+as.integer(g$label=="unknown_item")
  b <- as.logical(g$breach)
  stopifnot(sum(b)==1,sum(!b)>0)
  c(hit[b]-mean(possible[!b]),possible[b]-mean(hit[!b]))
},numeric(2))
cat(format(rowMeans(delta),digits=16),"\n")
