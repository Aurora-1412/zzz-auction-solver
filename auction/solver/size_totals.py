"""Conditional item draws for fixed footprints with size-specific price clues."""
from collections import OrderedDict
from itertools import product
from math import gcd

import numpy as np

from auction.solver.trials import AREA, GRADE, PRICE


def size_targets(domains):
    """Map area and item count to the exact total implied by rounded means."""
    targets = {}
    for key, pairs in domains.items():
        scope, kind = key.split('/')
        if not scope.endswith('格') or not scope[:-1].isdigit():
            continue
        size = int(scope[:-1])
        if size <= 0:
            continue
        unit = size if kind == '每格均价' else 1
        options = {n // unit: value for n, value in pairs if n % unit == 0}
        if size in targets:
            options = {n: v for n, v in options.items() if targets[size].get(n) == v}
        targets[size] = options
    return targets


class SizeTotals:
    """For each size, sum prior mass by (subtotal, 0/1/2/3+ reds).

    Every pool is already conditional on its footprint. Keep the likelihood
    of the price observation when mixing layouts. Other constraints (including
    the highest-grade witness) are checked jointly after the backward draws.
    """
    def __init__(self, targets, weights, check, peak_size=None):
        self.targets = targets
        self.weights = weights
        self.check = check
        self.peak_size = peak_size
        self.cache = OrderedDict()
        self.strides = {}
        self.bytes = 0
        self.budget = 96 * 1024**2

    def plan(self, groups, value):
        key = groups, value
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key][0]
        ticks = 0 if value is None else value // 50
        if ticks < 0 or value is not None and value % 50:
            return None
        stride = 0
        for group in groups:
            stride = gcd(stride, self.stride(group))
        if ticks % stride:
            return None
        start = np.zeros((4, 1))
        start[0, 0] = 1.
        levels = []
        prev = start
        stride = self.stride(groups[0]) if value is not None else 1
        allocated = 0
        for group in groups:
            self.check()
            ids = np.asarray(group, dtype=int)
            w = self.weights[ids]
            if w.sum() <= 0:
                return None
            w = w / w.sum()
            price = PRICE[ids] // 50 if value is not None else np.zeros_like(ids)
            red = (GRADE[ids] == 4).astype(int)
            levels.append((prev, ids, price, red, w, stride))
            next_stride = gcd(stride, self.stride(group))
            scale = stride // next_stride
            width = min(ticks // next_stride, (prev.shape[1]-1)*scale + int(price.max())//next_stride) + 1
            allocated += width * 32
            if allocated > self.budget:
                return NotImplemented
            nxt = np.zeros((4, width))
            for cost, is_red, prob in zip(price // next_stride, red, w):
                n = min((width - cost + scale - 1)//scale, prev.shape[1])
                if n <= 0 or prob <= 0:
                    continue
                band = nxt[:, cost:cost+n*scale:scale]
                band[is_red:] += prob * prev[:4-is_red, :n]
                if is_red:
                    band[3] += prob * prev[3, :n]
            prev = nxt
            stride = next_stride
        result = None
        index = ticks // stride
        if index < prev.shape[1] and prev[:, index].sum() > 0:
            result = (prev[:, index].copy(), ticks, levels)
        size = sum(a.nbytes for layer in levels for a in layer[:-1]) if result else 0
        while self.cache and (self.bytes + size > self.budget or len(self.cache) >= 128):
            self.bytes -= self.cache.popitem(last=False)[1][1]
        self.cache[key] = (result, size)
        self.bytes += size
        return result

    def stride(self, group):
        if group not in self.strides:
            self.strides[group] = max(1, gcd(*(int(PRICE[i]) // 50 for i in group)))
        return self.strides[group]

    def backtrack(self, plan, ranks, rng, picks, order):
        _, ticks, levels = plan
        remaining = np.full(len(ranks), ticks, dtype=int)
        for slot, (prev, ids, price, red, w, stride) in zip(reversed(order), reversed(levels)):
            self.check()
            # At the saturated bin a red item can follow either 2 or 3+ reds.
            diff = remaining[:, None] - price
            prior = ranks[:, None] - red
            ok = (diff >= 0) & (diff < prev.shape[1]*stride) & (prior >= 0) & (diff % stride == 0)
            dj = np.clip(diff // stride, 0, prev.shape[1]-1)
            mass = np.where(ok, prev[prior, dj], 0.)
            extra = np.where(ok & (ranks[:, None] == 3) & (red == 1), prev[3, dj], 0.)
            cdf = np.cumsum((mass + extra) * w, axis=1)
            u = np.minimum(rng.random(len(ranks)) * cdf[:, -1], np.nextafter(cdf[:, -1], 0.))
            col = (cdf <= u[:, None]).sum(1)
            row = np.arange(len(ranks))
            picks[slot] = ids[col]
            overflow = (extra[row, col] > 0) & ((mass[row, col] == 0) |
                                                (cdf[row, col] - u <= extra[row, col]*w[col]))
            ranks = prior[row, col] + overflow
            remaining -= price[col]

    def draw(self, slots, rng, draws):
        parts = {}
        for i, g in enumerate(slots):
            size = int(AREA[g[0]])
            parts.setdefault(size if size in self.targets else 0, []).append(i)
        if not self.targets.keys() <= parts.keys() or len(parts) > 4:
            return NotImplemented
        plans = []
        sizes = sorted(parts)
        for size in sizes:
            ix = parts[size]
            value = self.targets[size].get(len(ix)) if size else None
            if size and value is None:
                return None
            order = sorted(ix, key=lambda j: (-self.stride(slots[j]), len(slots[j]), slots[j]))
            plan = self.plan(tuple(slots[j] for j in order), value)
            if plan is None or plan is NotImplemented:
                return plan
            plans.append((order, plan))
        # Sum over the possible red counts across independent size groups.
        combos = np.array(list(product(*(np.flatnonzero(p[0]) for _, p in plans))))
        if self.peak_size in self.targets:
            # With any red, a highest-grade witness must itself be red.
            # With no red, the joint verifier still has to identify the top grade.
            combos = combos[(combos.sum(axis=1)==0) | (combos[:,sizes.index(self.peak_size)]>0)]
            if not len(combos):
                return None
        mass = np.prod([p[0][combos[:, j]] for j, (_, p) in enumerate(plans)], axis=0)
        bins = np.minimum(3, combos.sum(axis=1))
        probs = np.bincount(bins, weights=mass, minlength=4)
        alive = np.flatnonzero(probs)
        if not len(alive) or draws < len(alive):
            return NotImplemented
        # Oversample small strata without treating them as equally probable.
        quota = np.zeros(4, int)
        quota[alive] = max(1, draws // (2 * len(alive)))
        quota += rng.multinomial(draws - quota.sum(), probs / probs.sum())
        selected = []
        weights = []
        for r in alive:
            ix = np.flatnonzero(bins == r)
            selected.extend(rng.choice(ix, quota[r], p=mass[ix]/probs[r]))
            weights.extend([probs[r] * draws / quota[r]] * quota[r])
        perm = rng.permutation(draws)
        ranks = combos[np.asarray(selected)[perm]]
        picks = np.empty((len(slots), draws), dtype=np.int16)
        for j, (order, plan) in enumerate(plans):
            self.backtrack(plan, ranks[:, j], rng, picks, order)
        return picks, np.asarray(weights)[perm]
