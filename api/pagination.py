"""How a REST list pages: by number, as it always has, or by cursor.

`?page=` (with `?page_size=`, at most 100) answers `{count, next, previous,
results}` as before. `?cursor=` (empty for the first page) answers `{next,
previous, results}`: it never counts the table and never skips or repeats a row
when rows are added while a client walks the list. Follow `next` as it is; a
cursor is opaque, and one that cannot be read is a 404.

A list's cursor order is the `ordering` its query asks for (products), else the
view's `cursor_ordering`.
"""

from __future__ import annotations

from rest_framework.pagination import CursorPagination, PageNumberPagination

MAX_PAGE_SIZE = 100


class _Cursor(CursorPagination):
    page_size_query_param = 'page_size'
    max_page_size = MAX_PAGE_SIZE

    def __init__(self, page_size, ordering):
        self.page_size = page_size
        self.ordering = ordering

    def _get_position_from_instance(self, instance, ordering):
        # A price is a djmoney Money, whose text is "€11.00"; the next page's
        # `price__gt` needs the plain amount.
        position = super()._get_position_from_instance(instance, ordering)
        field = ordering[0].lstrip('-')
        value = instance.get(field) if isinstance(instance, dict) else getattr(instance, field)
        amount = getattr(value, 'amount', None)
        return str(amount) if amount is not None else position

    def decode_cursor(self, request):
        if not request.query_params.get(self.cursor_query_param):
            return None  # `?cursor=` with nothing in it asks for the first page
        return super().decode_cursor(request)


class MorpheusPagination(PageNumberPagination):
    page_size_query_param = 'page_size'
    max_page_size = MAX_PAGE_SIZE
    cursor_query_param = 'cursor'

    _cursor = None

    def paginate_queryset(self, queryset, request, view=None):
        if self.cursor_query_param not in request.query_params:
            return super().paginate_queryset(queryset, request, view)
        ordering = getattr(view, 'cursor_ordering', None) or '-pk'
        self._cursor = _Cursor(self.page_size, ordering)
        return self._cursor.paginate_queryset(queryset, request, view)

    def get_paginated_response(self, data):
        if self._cursor is not None:
            return self._cursor.get_paginated_response(data)
        return super().get_paginated_response(data)

    def get_paginated_response_schema(self, schema):
        response = super().get_paginated_response_schema(schema)
        response['required'] = ['results']
        response['properties']['count']['description'] = 'Only when paging by number.'
        return response

    def get_schema_operation_parameters(self, view):
        cursor = {
            'name': self.cursor_query_param,
            'required': False,
            'in': 'query',
            'description': (
                'Page by cursor instead of by number: send it empty for the first page, '
                'then follow `next`. The answer has no `count`.'
            ),
            'schema': {'type': 'string'},
        }
        return [*super().get_schema_operation_parameters(view), cursor]
