class Token:
    """A session token."""

    def __init__(self, raw):
        self.raw = raw

    def value(self):
        return self.raw
