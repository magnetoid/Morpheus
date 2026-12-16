"""What a copied product keeps of the original's search settings."""

from __future__ import annotations

from django.db import transaction

# Left out: the canonical address, the share image (the original's file), answers drawn
# from the original's reviews, and extra structured data, which may hold its codes.
_KEPT = (
    'description',
    'og_title',
    'og_description',
    'og_type',
    'twitter_card',
    'twitter_title',
    'twitter_description',
    'robots',
    'robots_extra',
    'sitemap_include',
    'focus_keyword',
    'schema_blocks',
    'provenance',
    'auto_filled',
)


def copy_seo(source, copy) -> None:
    """Give ``copy`` the settings the merchant chose for ``source``, with no title unless
    one was written: the row made on creation holds "<name> (copy)", and it would stay
    the page's title after the copy is renamed."""
    from plugins.installed.seo.models import Redirect, SeoMeta
    from plugins.installed.seo.services.slug_history import public_path_for

    theirs, mine = SeoMeta.for_obj(source), SeoMeta.for_obj(copy)
    with transaction.atomic():
        # The address may have been an earlier copy's, renamed since: its redirect would
        # answer before this product's page. A rule a person wrote stays.
        for rule in Redirect.objects.filter(
            from_path=public_path_for(copy), match_type=Redirect.MATCH_EXACT, source='auto_slug'
        ):
            rule.delete()
        if theirs is None:
            # No row: the product's own columns decide, and the copy has those.
            if mine is not None:
                mine.delete()
            return
        mine = mine or SeoMeta(content_type=theirs.content_type, object_id=str(copy.pk))
        for name in _KEPT:
            setattr(mine, name, getattr(theirs, name))
        mine.title = '' if theirs.auto_filled else theirs.title
        mine.save()
