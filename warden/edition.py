"""Public defaults for the distribution-specific extension points."""

PROFILE = "general"
PROTECTED = False
OTHER_RUNTIME = ".java-warden-fincone"
FOCUS = {}
RULES = set()
BLOCK = set()


def maven_args(root, items):
    """Additional project-specific Maven options, if applicable."""
    return []


def inspect(path, content, code, literal, emit):
    """The public edition only runs the shared checks."""
