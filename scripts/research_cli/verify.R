# Independent arithmetic on anonymous rows from stdin. No R packages or files.
a <- read.csv(file("stdin"), stringsAsFactors = FALSE)
stopifnot(nrow(a) > 0, all(table(a$case_id) == 6))
net <- with(a, equity * stock + index_weight * market +
            (1 - equity - index_weight - cost) * cash - cost)
stopifnot(max(abs(net - a$net)) < 1e-11)
u <- log1p(as.matrix(a[paste0("block.", 1:6)]))
stopifnot(max(abs(rowMeans(u) - a$utility)) < 1e-11)

# For equal probabilities and TV radius 1/6 the extreme distributions
# move all mass from one block to another. Enumerate all 36 transfers.
transfers <- expand.grid(from = 1:6, to = 1:6)
weights <- (1 - diag(6)[transfers$from, ] + diag(6)[transfers$to, ]) / 6
worst <- u %*% t(weights)
selected <- logical(nrow(a))
for (ix in split(seq_len(nrow(a)), a$case_id)) {
    eligible <- ix[a$eligible[ix] == 1]
    for (i in eligible) {
        rivals <- eligible[a$equity[eligible] != a$equity[i] |
                           a$index_weight[eligible] != a$index_weight[i]]
        selected[i] <- all(vapply(rivals, function(j)
            all(worst[i, ] - worst[j, ] > 1e-12), logical(1)))
    }
}
stopifnot(all(selected == a$chosen))
keep <- which(selected & a$arm != "wait")
wait <- which(a$arm == "wait")
delta <- net[keep] - net[wait[match(a$case_id[keep], a$case_id[wait])]]
cat(nrow(a), sprintf("%.15f", mean(tapply(delta, a$day[keep], mean))), length(keep))
