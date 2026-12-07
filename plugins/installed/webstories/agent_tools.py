"""Linda reads and sets a product's web story.

She switches it, keeps it out of search and leaves pages out. She does not write its words:
the shop publishes a story as its own page, and text a model wrote must be marked as such there
(EU AI Act Art. 50); the product's own text, which she can write, is what a story is built from.
"""

from __future__ import annotations

from morpheus.core import ToolError, ToolResult, tool

_SLUG = {'slug': {'type': 'string', 'description': "The product's slug"}}


def _find(slug: str):
    from plugins.installed.catalog.models import Product

    product = Product.objects.filter(slug=slug).first()
    if product is None:
        raise ToolError(f'no product with slug {slug!r}')
    return product


def _summary(product) -> ToolResult:
    from plugins.installed.webstories.controls import editor_pages
    from plugins.installed.webstories.models import WebStory

    story = WebStory.objects.filter(product=product).first()
    pages = editor_pages(product, story)
    return ToolResult(
        output={
            'product': product.slug,
            'built': bool(story and story.panels),
            'shown': story.is_published if story else True,
            'in_search': story.in_search if story else True,
            'listed_by_search': bool(story and story.is_indexable),
            'pages': [
                {
                    'key': p['key'],
                    'page': p['label'],
                    'shown': p['shown'],
                    'can_hide': not p['fixed'],
                    'text': p['text'] or p['automatic'],
                }
                for p in pages
            ],
        },
        display=f'{product.name}: story of {sum(p["shown"] for p in pages)} pages',
    )


@tool(
    name='webstories.get',
    description=(
        "A product's web story: whether it shows, whether search engines may list it, and its "
        'pages, with the key of each.'
    ),
    scopes=['catalog.read'],
    schema={'type': 'object', 'properties': dict(_SLUG), 'required': ['slug']},
)
def webstories_get_tool(*, slug: str) -> ToolResult:
    return _summary(_find(slug))


@tool(
    name='webstories.set',
    description=(
        "Show or hide a product's web story, let search engines list it or not, and leave pages "
        "out of it or put them back (page keys from webstories.get). A story's words come from "
        'the product; the merchant can change them in the product editor.'
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            **_SLUG,
            'shown': {'type': 'boolean'},
            'in_search': {'type': 'boolean'},
            'hide_pages': {'type': 'array', 'items': {'type': 'string'}},
            'show_pages': {'type': 'array', 'items': {'type': 'string'}},
        },
        'required': ['slug'],
    },
)
def webstories_set_tool(
    *,
    slug: str,
    shown: bool | None = None,
    in_search: bool | None = None,
    hide_pages: list[str] | None = None,
    show_pages: list[str] | None = None,
) -> ToolResult:
    from plugins.installed.webstories.controls import editor_pages, save

    product = _find(slug)
    hidden = {**dict.fromkeys(hide_pages or [], True), **dict.fromkeys(show_pages or [], False)}
    can_hide = {p['key'] for p in editor_pages(product, None) if not p['fixed']}
    unknown = [key for key in hidden if key not in can_hide]
    if unknown:
        raise ToolError(
            f'{", ".join(unknown)}: not a page that can be hidden ({", ".join(sorted(can_hide))})'
        )
    save(product, shown=shown, in_search=in_search, hidden=hidden)
    return _summary(product)
