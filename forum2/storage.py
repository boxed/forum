from whitenoise.storage import CompressedManifestStaticFilesStorage


class StaticFilesStorage(CompressedManifestStaticFilesStorage):
    """Content-hashed static files, so browsers can cache them forever.

    The old stylesheets left over from the previous forum (forum.css) refer to images that are long gone. Leave such
    references as they are instead of failing collectstatic, and with it the whole build.
    """

    def hashed_name(self, name, content=None, filename=None):
        try:
            return super().hashed_name(name, content, filename)
        except ValueError:
            if content is None and not self.exists(self.clean_name(name)):
                return name
            raise
