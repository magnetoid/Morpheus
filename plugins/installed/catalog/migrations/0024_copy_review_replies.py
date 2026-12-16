"""Copy the replies to reviews typed before v0.225.0 into ``Review.merchant_reply``.

They were kept as custom fields and shown nowhere. The table belongs to the metafields
app, which a store may not have, so it is read by name and only when it is there.
"""

from django.db import migrations
from django.utils.dateparse import parse_datetime


def copy_replies(apps, schema_editor):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        if 'metafields_metafield' not in connection.introspection.table_names(cursor):
            return
        cursor.execute(
            'SELECT m.object_id, m.key, m.value FROM metafields_metafield m '
            'JOIN django_content_type t ON t.id = m.content_type_id '
            "WHERE t.app_label = 'catalog' AND t.model = 'review' AND m.namespace = 'reviews' "
            "AND m.key IN ('merchant_reply', 'merchant_reply_at')"
        )
        found = {}
        for object_id, key, value in cursor.fetchall():
            found.setdefault(object_id, {})[key] = value
    Review = apps.get_model('catalog', 'Review')
    for pk, reply in found.items():
        if reply.get('merchant_reply'):
            Review.objects.filter(pk=pk, merchant_reply='').update(
                merchant_reply=reply['merchant_reply'],
                merchant_reply_at=parse_datetime(reply.get('merchant_reply_at') or ''),
            )


class Migration(migrations.Migration):
    dependencies = [('catalog', '0023_publish_at_and_review_reply')]

    operations = [migrations.RunPython(copy_replies, migrations.RunPython.noop)]
