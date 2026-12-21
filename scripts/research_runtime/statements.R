# Independently count comparable amounts and disagreements at accession level.
args <- commandArgs(trailingOnly=TRUE)
x <- read.csv(args[1], colClasses=c("character","character","numeric","numeric"),
              na.strings=c("NA",""))
stopifnot(!anyDuplicated(x[c("accession","field")]))
paired <- is.finite(x$observed) & is.finite(x$amount)
same <- x$observed[paired]==x$amount[paired]
cat(length(unique(x$accession)),sum(paired),sum(same),sum(!same),"\n")
