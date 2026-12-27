"""dynamics — the recommendation engine.

`recommend(block, *, request, customer, context_product=None)` turns a
configured :class:`DynamicBlock` into an ordered, de-duplicated list of
`catalog.Product` instances. One public function; one dispatch table.

Design rules:

* **Fail-soft.** A storefront render must never 500 because a query
  raised. Every strategy is wrapped; on error we return ``[]``.
* **Bounded.** Every queryset is sliced; ``limit`` is clamped to ``MAX``.
* **Cheap.** ``select_related('category')`` + ``prefetch_related('images')``
  on the final fetch so the carousel template never N+1s on price/image.
* **Reuse, don't rebuild.** Behavioral signals come from plugins that
  already record them — analytics (durable views), advanced_ecommerce
  (session recently-viewed), personalisation (precomputed co-purchase).
  Each is imported lazily and optionally; a disabled signal plugin just
  shrinks the candidate pool, it never errors.
"""

# ruff: noqa: PLC0415, S110 — PLC0415: inline imports keep optional signal
#       plugins soft dependencies (importing at module top would hard-couple
#       us to them and break the delete-dir litmus test). S110: the bare
#       try/except/pass guards are intentional — an absent/erroring signal
#       plugin must shrink the pool, never surface. Matches sibling plugins.

from __future__ import annotations

import logging
from collections import Counter

logger = logging.getLogger('morpheus.dynamics')

MAX_LIMIT = 24
# How deep to look into history when building affinity / recency signals.
HISTORY_LOOKBACK = 40
PAID_ORDER_STATUSES = ('confirmed', 'processing', 'fulfilled', 'shipped', 'delivered')


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def enabled_blocks(*, slot: str | None = None, surface: str | None = None) -> list:
    """The enabled blocks of one slot (or one surface), in their own order.

    A page asks once per slot it renders, four to six times; inside a request the
    enabled blocks are read once and each slot takes its own. Outside a request
    (a task, a test calling the tag directly) each call reads.
    """
    from core.errors.context import current_request
    from plugins.installed.dynamics.models import DynamicBlock

    request = current_request.get()
    if request is None:
        rows = DynamicBlock.objects.filter(enabled=True).prefetch_related('categories')
        rows = rows.filter(slot=slot) if slot is not None else rows.filter(surface=surface)
        rows = list(rows)
    else:
        every = getattr(request, '_morph_dynamic_blocks', None)
        if every is None:
            every = list(DynamicBlock.objects.filter(enabled=True).prefetch_related('categories'))
            request._morph_dynamic_blocks = every
        rows = [b for b in every if (b.slot == slot if slot is not None else b.surface == surface)]
    if slot is None:
        rows.sort(key=lambda b: b.sort_order)
    return rows


def recommend(block, *, request=None, customer=None, context_product=None) -> list:
    """Return up to ``block.limit`` products for ``block``.

    Never raises into a storefront render — any failure yields ``[]``.
    """
    try:
        limit = max(1, min(int(block.limit or 4), MAX_LIMIT))
    except (TypeError, ValueError):
        limit = 4

    strategy = block.strategy or 'for_you'
    dispatch = {
        'smart': _smart,
        'manual': _manual,
        'recently_viewed': _recently_viewed,
        'related': _related,
        'bought_together': _bought_together,
        'for_you': _for_you,
        'probability_grid': _probability_grid,
        'autopilot': _autopilot,
        'trending': _trending,
        'new_arrivals': _new_arrivals,
        'best_sellers': _best_sellers,
        'on_sale': _on_sale,
        'similar_price': _similar_price,
    }
    fn = dispatch.get(strategy, _for_you)

    try:
        ids = fn(
            block, request=request, customer=customer, context_product=context_product, limit=limit
        )
    except Exception:  # noqa: BLE001 — a bad block must not break the page
        logger.warning('dynamics: strategy %s failed', strategy, exc_info=True)
        return []

    ids = _apply_block_options(ids, block, request=request, customer=customer)
    return _materialize(ids, limit)


def _apply_block_options(ids, block, *, request=None, customer=None) -> list:
    """Post-strategy block options that can't live in the DB filter: drop the
    merchant's excluded ids + (optionally) already-purchased products, then pin
    the merchant's chosen ids to the front (preserving their order)."""
    excluded = {str(x) for x in (block.excluded_product_ids or [])}
    if block.exclude_purchased:
        excluded |= {str(p) for p in _purchased_ids(customer)}
    kept = [pid for pid in ids if str(pid) not in excluded]

    pinned_raw = [str(x) for x in (block.pinned_product_ids or []) if str(x) not in excluded]
    if pinned_raw:
        # Resolve the merchant's pinned ids to real, active product pks (same
        # type as the strategy output, so _materialize finds them) in the given
        # order, then prepend — a pin force-shows a product even if the strategy
        # wouldn't have picked it.
        from plugins.installed.catalog.models import Product

        by_str = {
            str(pk): pk
            for pk in Product.objects.shoppable()
            .filter(pk__in=pinned_raw)
            .values_list('pk', flat=True)
        }
        pinned_pks = [by_str[s] for s in pinned_raw if s in by_str]
        pinned_set = {str(x) for x in pinned_pks}
        kept = pinned_pks + [pid for pid in kept if str(pid) not in pinned_set]
    return kept


# ---------------------------------------------------------------------------
# Strategies — each returns an ORDERED list of product ids (may over-return;
# _materialize de-dupes, drops missing/inactive, and slices to `limit`).
# ---------------------------------------------------------------------------


def _manual(block, *, limit, **_) -> list:
    """Filtered catalog slice: category / tags / metafields, newest first, and
    products with a photo before those without (a shelf on the home page)."""
    from django.db.models import Exists, OuterRef

    from plugins.installed.catalog.models import ProductImage

    qs = _base_active_qs()
    qs = _apply_filters(qs, block)
    qs = qs.annotate(_has_photo=Exists(ProductImage.objects.filter(product=OuterRef('pk'))))
    return list(
        qs.order_by('-_has_photo', '-is_featured', '-created_at').values_list('pk', flat=True)[
            : limit * 2
        ]
    )


def _recently_viewed(block, *, request, customer, limit, **_) -> list:
    """Products this visitor recently looked at — session first, then durable."""
    return _recent_view_ids(request, customer, limit=limit * 3)


def _related(block, *, context_product, limit, **_) -> list:
    """Same primary category / shared tags / shared metafields as the PDP product."""
    if context_product is None:
        return []
    return _related_ids(context_product, limit=limit * 2)


def _bought_together(block, *, context_product, customer, limit, **_) -> list:
    """Co-purchase, reusing the personalisation plugin's precomputed scores.

    Falls back to a live OrderItem co-occurrence scan if that plugin is
    absent / has no rows yet for the anchor.
    """
    if context_product is None:
        return []
    ids = _copurchase_ids(context_product, limit=limit * 2)
    if not ids:
        ids = _live_copurchase_ids([context_product.pk], limit=limit * 2)
    return ids


def _for_you(block, *, request, customer, context_product, limit, **_) -> list:
    """The personalized blend — the "best next purchase for this user" path.

    Ranking pool, de-duplicated, then ordered by a simple weighted score:
      * co-purchase off the user's bought/viewed products  (weight 3)
      * recently-viewed                                     (weight 2)
      * products in the user's affinity categories          (weight 1)
    Already-purchased and in-cart products are excluded. Anonymous users
    fall back to popular/featured within their viewed categories, then
    global featured — so the block is never empty on a fresh session.
    """
    purchased = _purchased_ids(customer)
    in_cart = _cart_ids(request, customer)
    exclude = purchased | in_cart
    if context_product is not None:
        exclude.add(context_product.pk)

    score: Counter = Counter()

    # Signal 1 — co-purchase off everything the user has touched.
    seed_ids = list(purchased)[:HISTORY_LOOKBACK]
    recent = _recent_view_ids(request, customer, limit=HISTORY_LOOKBACK)
    seed_ids.extend(recent)
    if seed_ids:
        for pid in _live_copurchase_ids(seed_ids, limit=limit * 4):
            score[pid] += 3

    # Signal 2 — recently viewed (still wants buying).
    for pid in recent:
        score[pid] += 2

    # Signal 3 — category affinity → fill from the user's top categories.
    affinity_cats = _affinity_categories(purchased, recent)
    if affinity_cats:
        cat_qs = _base_active_qs().filter(
            models.Q(category_id__in=affinity_cats)
            | models.Q(additional_categories__in=affinity_cats)
        )
        cat_qs = _apply_filters(cat_qs, block)
        for pid in cat_qs.order_by('-is_featured', '-created_at').values_list('pk', flat=True)[
            : limit * 4
        ]:
            score[pid] += 1

    ranked = [pid for pid, _ in score.most_common() if pid not in exclude]

    # Anonymous / cold-start fallback: popular within viewed categories,
    # then global featured — applying the block's own filters.
    if len(ranked) < limit:
        fallback = _base_active_qs()
        if affinity_cats:
            fallback = fallback.filter(
                models.Q(category_id__in=affinity_cats)
                | models.Q(additional_categories__in=affinity_cats)
            )
        fallback = _apply_filters(fallback, block)
        for pid in fallback.order_by('-is_featured', '-created_at').values_list('pk', flat=True)[
            : limit * 4
        ]:
            if pid not in exclude and pid not in ranked:
                ranked.append(pid)

    return ranked


def _probability_grid(block, *, request, customer, limit, **_) -> list:
    """Returns products sorted by real-time purchase probability score for dynamic grid layout."""
    try:
        from plugins.installed.dynamics.models import DynamicGridItem
    except Exception:
        return []

    # Get items sorted by highest probability
    grid_items = (
        DynamicGridItem.objects.all().select_related('product').order_by('-purchase_probability')
    )

    # We may want to apply block filters (like categories/tags)
    product_qs = _base_active_qs()
    product_qs = _apply_filters(product_qs, block)
    allowed_pids = set(product_qs.values_list('pk', flat=True))

    ranked_pids = []
    for item in grid_items:
        if item.product_id in allowed_pids:
            ranked_pids.append(item.product_id)
            if len(ranked_pids) >= limit * 2:
                break

    # Fallback to _for_you if grid items are empty
    if not ranked_pids:
        return _for_you(
            block, request=request, customer=customer, context_product=None, limit=limit
        )

    return ranked_pids


def _autopilot(block, *, request, customer, limit, **_) -> list:
    """Self-optimizing per-visitor strategy: take the propensity-ranked candidate
    pool and Thompson-rerank it for THIS visitor's segment (bandit posterior +
    exploration floor + diversity cap). Degrades to the propensity / for-you order
    when the bandit has no signal yet — so it's never worse than probability_grid.
    """
    from plugins.installed.dynamics.reranker import thompson_rerank
    from plugins.installed.dynamics.segments import segment_for

    ids = _probability_grid(block, request=request, customer=customer, limit=limit * 3)
    if not ids:
        ids = _for_you(
            block, request=request, customer=customer, context_product=None, limit=limit * 3
        )
    if not ids:
        return []
    seg = block.segment_override or segment_for(request)
    overrides = {}
    if block.exploration_rate is not None:
        overrides['exploration_rate'] = block.exploration_rate
    if block.diversity_cap is not None:
        overrides['per_category_cap'] = block.diversity_cap
    return thompson_rerank(
        ids, seg, _propensity_map(ids), category_of=_category_map(ids), **overrides
    )


# ── Smart blend — the explainable surface default ─────────────────────────────

# Blend weights (sum to 1). Research-backed transparent scorecard: nightly
# purchase probability dominates, in-session affinity + trend personalize,
# recency keeps the shelf fresh. See docs/analysis/dynamic-merchandising-
# research-2026-07.md §2.
SMART_WEIGHTS = {'probability': 0.50, 'trend': 0.20, 'session': 0.20, 'recency': 0.10}
_SMART_POOL = 200
_DEFAULT_EXPLORATION = 0.10


def smart_scored(block, *, request=None) -> list:
    """Ordered ``[(product_id, score, components)]`` for the smart blend.

    Deterministic and fully explainable — ``components`` carries each factor
    (probability / trend / session / recency, all 0..1) so the dashboard can
    answer "why is this product here".
    """
    from datetime import timedelta

    from django.utils import timezone

    qs = _apply_filters(_base_active_qs(), block)
    rows = list(qs.order_by('-created_at').values_list('pk', 'slug', 'category_id')[:_SMART_POOL])
    if not rows:
        return []
    ids = [r[0] for r in rows]
    prob = _propensity_map(ids)
    views = _view_counts(timezone.now() - timedelta(days=7))
    max_views = max((views.get(slug, 0) for _, slug, _ in rows), default=0)
    session_cats = _session_category_ids(request)

    n = len(rows)
    scored = []
    for idx, (pid, slug, cat_id) in enumerate(rows):  # rows are newest-first
        components = {
            'probability': float(prob.get(pid, 0.0)),
            'trend': (views.get(slug, 0) / max_views) if max_views else 0.0,
            'session': 1.0 if (cat_id and cat_id in session_cats) else 0.0,
            'recency': 1.0 - (idx / (n - 1)) if n > 1 else 1.0,
        }
        score = sum(SMART_WEIGHTS[k] * v for k, v in components.items())
        scored.append((pid, score, components))
    scored.sort(key=lambda t: t[1], reverse=True)
    return scored


def _session_category_ids(request) -> set:
    """Category ids of the products viewed in THIS session (consent-light,
    in-session personalization — no profile required)."""
    try:
        session = getattr(request, 'session', None)
        slugs = list((session.get('recently_viewed') if session else []) or [])[:20]
        if not slugs:
            return set()
        return set(
            _base_active_qs().filter(slug__in=slugs).values_list('category_id', flat=True)
        ) - {None}
    except Exception:  # noqa: BLE001 — affinity is optional
        return set()


def _smart(block, *, request, customer, limit, **_) -> list:
    """The explainable blend + exploration floor + diversity cap.

    Floor: ``ceil(exploration_rate × limit)`` tail positions go to the
    least-exposed products (fewest bandit trials, newest first) so the
    scorecard never permanently entombs new items (research §6/#7).
    """
    from math import ceil

    scored = smart_scored(block, request=request)
    if not scored:
        return _for_you(
            block, request=request, customer=customer, context_product=None, limit=limit
        )
    ordered = [pid for pid, _, _ in scored]

    rate = block.exploration_rate if block.exploration_rate is not None else _DEFAULT_EXPLORATION
    n_explore = min(ceil(rate * limit), limit - 1) if rate and rate > 0 and limit > 1 else 0
    if n_explore:
        keep = ordered[: limit - n_explore]
        explore = exploration_picks(block, exclude=set(keep), count=n_explore)
        chosen = set(keep) | set(explore)
        ordered = keep + explore + [pid for pid in ordered if pid not in chosen]

    cap = block.diversity_cap
    if cap:
        from plugins.installed.dynamics.reranker import _cap_by_category

        ordered = _cap_by_category(ordered, _category_map(ordered), cap)
    return ordered


def exploration_picks(block, *, exclude: set, count: int) -> list:
    """Least-exposed products for the exploration floor: fewest bandit trials
    first (no arm = never shown = first in line), newest first within a tie."""
    from django.db.models import Sum

    from plugins.installed.dynamics.models import BanditArm

    qs = _apply_filters(_base_active_qs(), block).exclude(pk__in=exclude)
    pool = list(qs.order_by('-created_at').values_list('pk', flat=True)[:100])
    if not pool:
        return []
    trials = dict(
        BanditArm.objects.filter(product_id__in=pool)
        .values('product_id')
        .annotate(t=Sum('trials'))
        .values_list('product_id', 't')
    )
    pool.sort(key=lambda pid: trials.get(pid, 0) or 0)  # stable → newest-first within ties
    return pool[:count]


def explain_block(block, *, request=None, customer=None) -> list[dict]:
    """Dashboard preview: the block's picks with per-product score breakdown.

    ``smart`` gets the full component breakdown + pinned/explore flags; other
    strategies get rank + purchase probability (the shared signal).
    """
    products = recommend(block, request=request, customer=customer, context_product=None)
    if not products:
        return []
    ids = [p.pk for p in products]
    prob = _propensity_map(ids)

    breakdown: dict = {}
    explore_ids: set = set()
    if block.strategy == 'smart':
        scored = smart_scored(block, request=request)
        breakdown = {pid: (score, comps) for pid, score, comps in scored}
        try:
            limit = max(1, min(int(block.limit or 4), MAX_LIMIT))
        except (TypeError, ValueError):
            limit = 4
        rate = (
            block.exploration_rate if block.exploration_rate is not None else _DEFAULT_EXPLORATION
        )
        if rate and rate > 0 and limit > 1:
            from math import ceil

            n_explore = min(ceil(rate * limit), limit - 1)
            keep = [pid for pid, _, _ in scored][: limit - n_explore]
            explore_ids = set(exploration_picks(block, exclude=set(keep), count=n_explore))

    pinned = {str(x) for x in (block.pinned_product_ids or [])}
    out = []
    for p in products:
        score, comps = breakdown.get(p.pk, (float(prob.get(p.pk, 0.0)), {}))
        flags = []
        if str(p.pk) in pinned:
            flags.append('pinned')
        if p.pk in explore_ids:
            flags.append('explore')
        out.append({'product': p, 'score': score, 'components': comps, 'flags': flags})
    return out


def reason_label(block) -> str:
    """A short shopper-facing 'why' label for a block's products (B3 show_reason).
    Strategy-derived — cheap, no per-product computation."""
    return {
        'smart': 'Picked for you',
        'trending': 'Trending now',
        'new_arrivals': 'New arrival',
        'best_sellers': 'Bestseller',
        'on_sale': 'On sale',
        'similar_price': 'Similar price',
        'related': 'Related',
        'bought_together': 'Often bought together',
        'recently_viewed': 'You viewed this',
    }.get(block.strategy, 'Recommended for you')


def _trending(block, *, limit, **_) -> list:
    """Highest product-view velocity over the last 7 days — what's hot now.
    Falls back to newest when analytics has no views."""
    from datetime import timedelta

    from django.utils import timezone

    views = _view_counts(timezone.now() - timedelta(days=7))
    slug_to_pid = dict(_apply_filters(_base_active_qs(), block).values_list('slug', 'pk'))
    ranked = sorted((s for s in views if s in slug_to_pid), key=lambda s: views[s], reverse=True)
    pids = [slug_to_pid[s] for s in ranked[: limit * 2]]
    return pids or _new_arrivals(block, limit=limit)


def _new_arrivals(block, *, limit, **_) -> list:
    """Newest active products first (respecting the block's filters)."""
    qs = _apply_filters(_base_active_qs(), block).order_by('-created_at')
    return list(qs.values_list('pk', flat=True)[: limit * 2])


def _best_sellers(block, *, limit, **_) -> list:
    """Most units sold in paid orders over the last 90 days, and nothing before
    the first sale: the newest products are not best sellers, and the block's
    heading would say they are."""
    from datetime import timedelta

    from django.utils import timezone

    units = _units_sold(timezone.now() - timedelta(days=90))
    allowed = set(_apply_filters(_base_active_qs(), block).values_list('pk', flat=True))
    ranked = sorted((p for p in units if p in allowed), key=lambda p: units[p], reverse=True)
    return ranked[: limit * 2]


def _on_sale(block, *, limit, **_) -> list:
    """Active products whose compare-at price beats the current price."""
    rows = (
        _apply_filters(_base_active_qs(), block)
        .filter(compare_at_price__isnull=False)
        .order_by('-is_featured', '-created_at')
        .values_list('pk', 'price', 'compare_at_price')
    )
    return [pid for pid, price, cmp in rows if cmp and price and cmp > price][: limit * 2]


def _similar_price(block, *, context_product, limit, **_) -> list:
    """Product-page strategy: other products within ±30% of this one's price,
    nearest first."""
    if context_product is None or getattr(context_product, 'price', None) is None:
        return []
    from decimal import Decimal

    anchor = context_product.price.amount
    lo, hi = anchor * Decimal('0.7'), anchor * Decimal('1.3')
    rows = (
        _apply_filters(_base_active_qs(), block)
        .exclude(pk=context_product.pk)
        .values_list('pk', 'price')
    )
    near = [
        (pid, abs(price - anchor)) for pid, price in rows if price is not None and lo <= price <= hi
    ]
    near.sort(key=lambda t: t[1])
    return [pid for pid, _ in near][: limit * 2]


def _propensity_map(ids) -> dict:
    """product_id -> Phase-1 purchase_probability, for the reranker blend."""
    from plugins.installed.dynamics.models import DynamicGridItem

    return dict(
        DynamicGridItem.objects.filter(product_id__in=ids).values_list(
            'product_id', 'purchase_probability'
        )
    )


def _category_map(ids) -> dict:
    """product_id -> category_id, for the reranker's per-category diversity cap."""
    return dict(_base_active_qs().filter(pk__in=ids).values_list('pk', 'category_id'))


def calculate_grid_probabilities(
    *, sales_window_days: int = 60, view_window_days: int = 30, trend_window_days: int = 14
) -> dict:
    """Recompute ``DynamicGridItem.purchase_probability`` for every active product
    from REAL behavioural signals — the data-driven replacement for the former
    mock (which returned a constant ~0.4 for everything).

    Transparent weighted scorecard; each component is min-max normalized ACROSS
    the active catalog to [0, 1] so the score is calibrated and catalog-relative::

        intent   purchases ÷ views (conversion — strongest intent signal)  0.30
        sales    units sold in the sales window                             0.30
        demand   product-view volume (interest)                             0.20
        trend    recent-vs-prior view velocity (momentum)                   0.15
        quality  avg rating + featured + on-sale bumps                      0.05
      × inventory_factor  (tracked & out-of-stock → 0, low → 0.5, else 1)

    Bulk-aggregated (a handful of GROUP BY queries + one write pass), so it is
    safe to run nightly in a Celery worker. Signal plugins (analytics, inventory,
    reviews) are read lazily and fail-soft: an absent one simply drops its term.
    Returns ``{'updated': n}`` for the scheduler log.
    """
    from datetime import timedelta

    from django.utils import timezone

    from plugins.installed.catalog.models import Product

    now = timezone.now()
    products = list(
        Product.objects.shoppable().values(
            'pk',
            'slug',
            'name',
            'is_featured',
            'track_inventory',
            'price',
            'compare_at_price',
            'category__name',
        )
    )
    if not products:
        return {'updated': 0}
    pids = [p['pk'] for p in products]

    # Raw signals (each a bulk GROUP BY; optional plugins fail soft to empty).
    units_sales = _units_sold(now - timedelta(days=sales_window_days))
    units_intent = _units_sold(now - timedelta(days=view_window_days))
    views_demand = _view_counts(now - timedelta(days=view_window_days))
    views_recent = _view_counts(now - timedelta(days=trend_window_days))
    views_prior = _view_counts(
        now - timedelta(days=2 * trend_window_days),
        until=now - timedelta(days=trend_window_days),
    )
    ratings = _ratings(pids)
    inv_factor = _inventory_factors(pids, {p['pk'] for p in products if p['track_inventory']})

    raw_sales, raw_demand, raw_intent, raw_trend, quality = {}, {}, {}, {}, {}
    for p in products:
        pid, slug = p['pk'], p['slug']
        v_demand = views_demand.get(slug, 0)
        raw_sales[pid] = float(units_sales.get(pid, 0))
        raw_demand[pid] = float(v_demand)
        raw_intent[pid] = min(1.0, units_intent.get(pid, 0) / v_demand) if v_demand else 0.0
        raw_trend[pid] = views_recent.get(slug, 0) / max(views_prior.get(slug, 0), 1)
        q = ratings.get(pid, 0.0)
        if p['is_featured']:
            q += 0.3
        if p['compare_at_price'] and p['price'] and p['compare_at_price'] > p['price']:
            q += 0.2
        quality[pid] = min(1.0, q)

    n_sales = _minmax(raw_sales, pids)
    n_demand = _minmax(raw_demand, pids)
    n_intent = _minmax(raw_intent, pids)
    n_trend = _minmax(raw_trend, pids)

    scores = {}
    for p in products:
        pid = p['pk']
        blended = (
            0.30 * n_intent[pid]
            + 0.30 * n_sales[pid]
            + 0.20 * n_demand[pid]
            + 0.15 * n_trend[pid]
            + 0.05 * quality[pid]
        ) * inv_factor.get(pid, 1.0)
        scores[pid] = max(0.0, min(1.0, blended))
    return {'updated': _persist_scores(products, scores, now)}


def _persist_scores(products, scores, now) -> int:
    """Write purchase_probability + denormalized display fields to DynamicGridItem
    in two bulk passes (create new rows, update existing)."""
    from plugins.installed.dynamics.models import DynamicGridItem

    pids = [p['pk'] for p in products]
    existing = {gi.product_id: gi for gi in DynamicGridItem.objects.filter(product_id__in=pids)}
    to_create, to_update = [], []
    for p in products:
        pid = p['pk']
        gi = existing.get(pid)
        if gi is not None:
            gi.purchase_probability = scores[pid]
            gi.title = (p['name'] or '')[:255]
            gi.genre = (p['category__name'] or '')[:100]
            gi.last_calculated_at = now
            to_update.append(gi)
        else:
            to_create.append(
                DynamicGridItem(
                    product_id=pid,
                    title=(p['name'] or '')[:255],
                    genre=(p['category__name'] or '')[:100],
                    price=p['price'] or 0,
                    purchase_probability=scores[pid],
                    last_calculated_at=now,
                )
            )
    if to_create:
        DynamicGridItem.objects.bulk_create(to_create, batch_size=500)
    if to_update:
        DynamicGridItem.objects.bulk_update(
            to_update,
            ['purchase_probability', 'title', 'genre', 'last_calculated_at'],
            batch_size=500,
        )
    return len(to_create) + len(to_update)


def _units_sold(since, until=None) -> dict:
    """product_id -> units sold in PAID orders in the window (canonical statuses)."""
    from django.db.models import Sum

    from plugins.installed.orders.services import paid_order_items_qs

    qs = paid_order_items_qs().filter(order__placed_at__gte=since)
    if until is not None:
        qs = qs.filter(order__placed_at__lt=until)
    rows = qs.values('product_id').annotate(u=Sum('quantity'))
    return {r['product_id']: (r['u'] or 0) for r in rows if r['product_id']}


def _view_counts(since, until=None) -> dict:
    """product_slug -> product_view events in the window. Analytics is optional."""
    try:
        from django.db.models import Count

        from plugins.installed.analytics.models import AnalyticsEvent
    except Exception:  # noqa: BLE001 - analytics plugin disabled
        return {}
    qs = AnalyticsEvent.objects.filter(kind='product_view', created_at__gte=since).exclude(
        product_slug=''
    )
    if until is not None:
        qs = qs.filter(created_at__lt=until)
    return {r['product_slug']: r['n'] for r in qs.values('product_slug').annotate(n=Count('id'))}


def _ratings(pids) -> dict:
    """product_id -> avg rating normalized to [0,1]. Reviews are optional."""
    try:
        from django.db.models import Avg

        from plugins.installed.catalog.models import ProductReview
    except Exception:  # noqa: BLE001 - reviews unavailable
        return {}
    try:
        rows = (
            ProductReview.objects.filter(product_id__in=pids)
            .values('product_id')
            .annotate(a=Avg('rating'))
        )
        return {r['product_id']: min(1.0, (r['a'] or 0) / 5.0) for r in rows}
    except Exception:  # noqa: BLE001 - ProductReview shape differs
        return {}


def _inventory_factors(pids, tracking_pids) -> dict:
    """product_id -> stock factor in [0,1]. Only products that TRACK inventory and
    are out/low are penalized (out -> 0, <5 -> 0.5). Inventory is an optional
    plugin; absent -> every product neutral (1.0)."""
    factors = {pid: 1.0 for pid in pids}
    if not tracking_pids:
        return factors
    try:
        from django.db.models import F, Sum

        from plugins.installed.inventory.models import StockLevel
    except Exception:  # noqa: BLE001 - inventory plugin disabled
        return factors
    rows = (
        StockLevel.objects.filter(variant__product_id__in=tracking_pids)
        .values('variant__product_id')
        .annotate(avail=Sum(F('quantity') - F('reserved_quantity')))
    )
    for r in rows:
        avail = r['avail'] or 0
        if avail <= 0:
            factors[r['variant__product_id']] = 0.0
        elif avail < 5:
            factors[r['variant__product_id']] = 0.5
    return factors


def _minmax(raw: dict, pids: list) -> dict:
    """Min-max normalize component values across the catalog to [0,1]. A flat
    (all-equal) input yields all zeros — no signal to differentiate on."""
    vals = [raw.get(pid, 0.0) for pid in pids]
    lo, hi = min(vals), max(vals)
    if hi <= lo:
        return {pid: 0.0 for pid in pids}
    span = hi - lo
    return {pid: (raw.get(pid, 0.0) - lo) / span for pid in pids}


# ---------------------------------------------------------------------------
# Signal helpers (each optional / lazy / fail-soft)
# ---------------------------------------------------------------------------


def _recent_view_ids(request, customer, *, limit) -> list:
    """Ordered recently-viewed product ids. Session slugs first (freshest,
    works for anonymous), then durable analytics rows for logged-in users."""
    from plugins.installed.catalog.models import Product

    slugs: list[str] = []
    session = getattr(request, 'session', None)
    if session is not None:
        slugs = list(session.get('recently_viewed', []) or [])

    # Durable per-customer history from analytics (optional plugin).
    if customer is not None and getattr(customer, 'is_authenticated', False):
        try:
            from plugins.installed.analytics.models import AnalyticsEvent

            durable = (
                AnalyticsEvent.objects.filter(customer=customer, kind='product_view')
                .exclude(product_slug='')
                .order_by('-created_at')
                .values_list('product_slug', flat=True)[: limit * 2]
            )
            for s in durable:
                if s not in slugs:
                    slugs.append(s)
        except Exception:  # noqa: BLE001 — analytics plugin may be disabled
            pass

    if not slugs:
        return []
    slugs = slugs[:limit]
    by_slug = dict(Product.objects.shoppable().filter(slug__in=slugs).values_list('slug', 'pk'))
    return [by_slug[s] for s in slugs if s in by_slug]


def _related_ids(product, *, limit) -> list:
    """Same primary category → shared tags → shared metafields."""
    out: list = []
    seen: set = {product.pk}

    def _take(qs):
        for pid in qs.values_list('pk', flat=True)[: limit * 2]:
            if pid not in seen:
                seen.add(pid)
                out.append(pid)

    if product.category_id:
        _take(
            _base_active_qs()
            .filter(category_id=product.category_id)
            .exclude(pk=product.pk)
            .order_by('-is_featured', '-created_at')
        )

    if len(out) < limit:
        tag_names = list(product.tags.names())
        if tag_names:
            _take(
                _base_active_qs()
                .filter(tags__name__in=tag_names)
                .exclude(pk=product.pk)
                .distinct()
                .order_by('-is_featured', '-created_at')
            )

    if len(out) < limit:
        _take(_metafield_neighbours_qs(product))

    return out


def _copurchase_ids(product, *, limit) -> list:
    """Reuse the personalisation plugin's precomputed co-purchase scores."""
    try:
        from plugins.installed.personalisation.services import related_to
    except Exception:  # noqa: BLE001 — personalisation plugin not installed
        return []
    try:
        return [p.pk for p in related_to(product, k=limit)]
    except Exception:  # noqa: BLE001
        return []


def _live_copurchase_ids(anchor_ids, *, limit) -> list:
    """Live co-occurrence scan: products that appeared in paid orders
    alongside any of ``anchor_ids``, ranked by co-occurrence count.

    Bounded by HISTORY_LOOKBACK anchors + a sliced OrderItem scan so it's
    safe to call at serve time on a modest catalog.
    """
    if not anchor_ids:
        return []
    from plugins.installed.orders.models import OrderItem

    anchor_set = set(anchor_ids)
    order_ids = list(
        OrderItem.objects.filter(
            product_id__in=anchor_set,
            order__status__in=PAID_ORDER_STATUSES,
        )
        .order_by('-order__placed_at')
        .values_list('order_id', flat=True)[: HISTORY_LOOKBACK * 4]
    )
    if not order_ids:
        return []

    counts: Counter = Counter()
    rows = OrderItem.objects.filter(order_id__in=order_ids).values_list('product_id', flat=True)
    for pid in rows:
        if pid and pid not in anchor_set:
            counts[pid] += 1
    return [pid for pid, _ in counts.most_common(limit)]


def _affinity_categories(purchased_ids, viewed_ids) -> list:
    """Top categories by combined purchase + view weight."""
    from plugins.installed.catalog.models import Product

    pids = list(purchased_ids)[:HISTORY_LOOKBACK] + list(viewed_ids)[:HISTORY_LOOKBACK]
    if not pids:
        return []
    cat_rows = (
        Product.objects.filter(pk__in=pids)
        .exclude(category_id=None)
        .values_list('category_id', flat=True)
    )
    counts = Counter(cat_rows)
    return [cid for cid, _ in counts.most_common(5)]


def _purchased_ids(customer) -> set:
    """Product ids the customer has already bought (any non-cancelled order)."""
    if customer is None or not getattr(customer, 'is_authenticated', False):
        return set()
    from plugins.installed.orders.models import OrderItem

    return set(
        OrderItem.objects.filter(order__customer=customer)
        .exclude(order__status__in=('cancelled', 'refunded'))
        .values_list('product_id', flat=True)
    )


def _cart_ids(request, customer) -> set:
    """Product ids currently in the visitor's cart (session or customer)."""
    from plugins.installed.orders.models import Cart

    cart = None
    try:
        if customer is not None and getattr(customer, 'is_authenticated', False):
            cart = Cart.objects.filter(customer=customer).order_by('-updated_at').first()
        if cart is None:
            session = getattr(request, 'session', None)
            key = getattr(session, 'session_key', None) if session is not None else None
            if key:
                cart = Cart.objects.filter(session_key=key).order_by('-updated_at').first()
    except Exception:  # noqa: BLE001
        return set()
    if cart is None:
        return set()
    return set(cart.items.values_list('product_id', flat=True))


# ---------------------------------------------------------------------------
# Querysets + filters
# ---------------------------------------------------------------------------


def _base_active_qs():
    from plugins.installed.catalog.models import Product

    return Product.objects.shoppable()


def _apply_filters(qs, block):
    """Apply a block's declarative category / tag / metafield filters. A category
    brings its subcategories, as everywhere in the shop (catalog.category_tree)."""
    categories = list(block.categories.all())
    if categories:
        from plugins.installed.catalog.category_tree import in_categories

        qs = qs.filter(in_categories(categories)).distinct()

    tags = block.tags or []
    if isinstance(tags, list) and tags:
        qs = qs.filter(tags__name__in=tags).distinct()

    if block.metafield_key:
        mf_ids = _metafield_product_ids(block.metafield_key, block.metafield_value)
        if mf_ids is not None:
            qs = qs.filter(pk__in=mf_ids)

    # B2 extra filters — price band + out-of-stock.
    if block.price_min is not None or block.price_max is not None:
        from django.conf import settings
        from djmoney.money import Money

        cur = settings.STORE_CURRENCY
        if block.price_min is not None:
            qs = qs.filter(price__gte=Money(block.price_min, cur))
        if block.price_max is not None:
            qs = qs.filter(price__lte=Money(block.price_max, cur))
    if block.exclude_out_of_stock:
        in_stock = _in_stock_ids()
        if in_stock is not None:
            qs = qs.filter(pk__in=in_stock)

    return qs


def _in_stock_ids():
    """Product ids with > 0 available stock (summed over variants). Returns None
    when the inventory plugin is absent so the caller skips the filter."""
    try:
        from django.db.models import F, Sum

        from plugins.installed.inventory.models import StockLevel
    except Exception:  # noqa: BLE001 — inventory plugin disabled
        return None
    rows = (
        StockLevel.objects.values('variant__product_id')
        .annotate(avail=Sum(F('quantity') - F('reserved_quantity')))
        .filter(avail__gt=0)
    )
    return [r['variant__product_id'] for r in rows]


def _metafield_product_ids(key, value):
    """Product ids carrying ``key`` (and ``value`` if given). Returns None
    when the metafields plugin is absent so the caller skips the filter."""
    try:
        from django.contrib.contenttypes.models import ContentType

        from plugins.installed.catalog.models import Product
        from plugins.installed.metafields.models import Metafield
    except Exception:  # noqa: BLE001 — metafields plugin not installed
        return None
    ct = ContentType.objects.get_for_model(Product)
    rows = Metafield.objects.filter(content_type=ct, key=key)
    if value:
        rows = rows.filter(value=value)
    return list(rows.values_list('object_id', flat=True))


def _metafield_neighbours_qs(product):
    """Other active products sharing any of ``product``'s metafield (key,value)."""
    try:
        from django.contrib.contenttypes.models import ContentType

        from plugins.installed.catalog.models import Product
        from plugins.installed.metafields.models import Metafield
    except Exception:  # noqa: BLE001
        return _base_active_qs().none()
    ct = ContentType.objects.get_for_model(Product)
    pairs = list(
        Metafield.objects.filter(content_type=ct, object_id=str(product.pk)).values_list(
            'key', 'value'
        )
    )
    if not pairs:
        return _base_active_qs().none()
    q = models.Q()
    for key, val in pairs:
        q |= models.Q(key=key, value=val)
    neighbour_ids = (
        Metafield.objects.filter(content_type=ct)
        .filter(q)
        .exclude(object_id=str(product.pk))
        .values_list('object_id', flat=True)
    )
    return (
        _base_active_qs().filter(pk__in=list(neighbour_ids)).order_by('-is_featured', '-created_at')
    )


def _materialize(ids, limit) -> list:
    """De-dupe (preserving order), fetch active products, slice to limit."""
    from plugins.installed.catalog.models import Product

    seen: set = set()
    ordered: list = []
    for pid in ids:
        if pid not in seen:
            seen.add(pid)
            ordered.append(pid)
        if len(ordered) >= limit:
            break
    if not ordered:
        return []
    by_id = {
        p.pk: p
        for p in (
            Product.objects.shoppable()
            .filter(pk__in=ordered)
            .select_related('category')
            .prefetch_related('images')
        )
    }
    return [by_id[pid] for pid in ordered if pid in by_id]


def see_all_url(block) -> str:
    """The shop page that lists everything a block picks from, or '' when none can.

    A one-category block is that shelf; New in without filters is the newest
    products. Tags, metafields and a price band have no listing that shows the
    same set, and Best sellers has no such sort, so they get no link.
    """
    from django.urls import NoReverseMatch, reverse

    if (
        block.tags
        or block.metafield_key
        or block.price_min is not None
        or block.price_max is not None
    ):
        return ''
    categories = list(block.categories.all())
    try:
        if block.strategy == 'manual' and len(categories) == 1:
            return reverse('storefront:category_detail', args=[categories[0].slug])
        if block.strategy == 'new_arrivals' and not categories:
            return reverse('storefront:product_list') + '?sort=newest'
    except NoReverseMatch:
        pass
    return ''


def rebuild_bandit_posteriors(*, window_days: int = 30) -> dict:
    """Rebuild every BanditArm posterior from real product-view engagement,
    bucketed by anonymous segment. A view earns reward 1.0 when its session went
    on to convert (a cart / checkout / purchase event in the window), else a 0.1
    engagement floor; ``alpha = 1 + Σreward``, ``beta = 1 + (trials − Σreward)``.
    So an arm whose views tend to precede conversions in a segment draws higher.
    Analytics is optional (absent → no-op). Nightly Celery job."""
    from collections import defaultdict
    from datetime import timedelta

    from django.utils import timezone

    from plugins.installed.dynamics.segments import segment_of

    try:
        from plugins.installed.analytics.models import AnalyticsEvent
    except Exception:  # noqa: BLE001 — analytics plugin disabled
        return {'updated': 0, 'skipped': 'analytics unavailable'}

    cutoff = timezone.now() - timedelta(days=window_days)
    converted = set(
        AnalyticsEvent.objects.filter(
            kind__in=('cart', 'checkout', 'purchase'), created_at__gte=cutoff
        )
        .exclude(session_id=None)
        .values_list('session_id', flat=True)
    )
    slug_to_pid = dict(_base_active_qs().values_list('slug', 'pk'))
    agg: dict = defaultdict(lambda: [0, 0.0])  # (pid, segment) -> [trials, reward]
    views = (
        AnalyticsEvent.objects.filter(kind='product_view', created_at__gte=cutoff)
        .exclude(product_slug='')
        .values(
            'product_slug', 'session_id', 'created_at', 'session__device', 'session__customer_id'
        )
    )
    for v in views.iterator():
        pid = slug_to_pid.get(v['product_slug'])
        if pid is None:
            continue
        hour = timezone.localtime(v['created_at']).hour
        seg = segment_of(v['session__device'] or 'desktop', hour, bool(v['session__customer_id']))
        cell = agg[(pid, seg)]
        cell[0] += 1
        cell[1] += 1.0 if v['session_id'] in converted else 0.1
    return {'updated': _upsert_arms(agg)}


def _upsert_arms(agg) -> int:
    """Two-pass bulk upsert of BanditArm rows from an
    (product_id, segment) -> [trials, reward] aggregate."""
    from plugins.installed.dynamics.models import BanditArm

    existing = {(a.product_id, a.segment): a for a in BanditArm.objects.all()}
    to_create, to_update = [], []
    for (pid, seg), (trials, reward) in agg.items():
        alpha = 1.0 + reward
        beta = 1.0 + max(0.0, trials - reward)
        arm = existing.get((pid, seg))
        if arm is not None:
            arm.alpha, arm.beta, arm.trials, arm.reward = alpha, beta, trials, reward
            to_update.append(arm)
        else:
            to_create.append(
                BanditArm(
                    product_id=pid,
                    segment=seg,
                    alpha=alpha,
                    beta=beta,
                    trials=trials,
                    reward=reward,
                )
            )
    if to_create:
        BanditArm.objects.bulk_create(to_create, batch_size=500)
    if to_update:
        BanditArm.objects.bulk_update(
            to_update, ['alpha', 'beta', 'trials', 'reward'], batch_size=500
        )
    return len(to_create) + len(to_update)


# `models` is imported lazily-at-module-scope only for Q() expressions used
# in the filter helpers; keep it here so those helpers read naturally.
from django.db import models  # noqa: E402
