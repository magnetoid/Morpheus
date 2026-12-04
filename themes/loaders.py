"""Theme-aware Django template loaders."""

import os

from django.template.loaders.cached import Loader as DjangoCachedLoader
from django.template.loaders.filesystem import Loader as FilesystemLoader


class ThemeLoader(FilesystemLoader):
    """Resolves templates from the active theme directory first."""

    def get_dirs(self):
        from themes.registry import theme_registry

        dirs = []
        theme = theme_registry.active
        if theme:
            theme_templates = theme.templates_dir
            if os.path.isdir(theme_templates):
                dirs.append(theme_templates)
        return dirs


class CachedLoader(DjangoCachedLoader):
    """Django's cached loader, with one cache per active theme.

    Naming the loaders in settings switches Django's own cached loader off, so
    until v0.204.2 every page read and compiled each of its templates from disk
    on every request: about 40% of a dashboard page's time. ThemeLoader answers
    from the active theme's folder first, so a compiled template belongs to the
    theme that was active when it was read. The key carries that theme's name,
    and a theme switched while the process runs never gets another's templates.
    """

    def cache_key(self, template_name, skip=None):
        from themes.registry import theme_registry

        theme = theme_registry.active
        return f'{theme.name if theme else ""}:{super().cache_key(template_name, skip)}'
