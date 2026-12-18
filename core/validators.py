import re

# Letters in any language, with spaces, dots, apostrophes and hyphens between them: "José Müller-O'Brien"
NAME_RE = re.compile(r"^[^\W\d_]+(?:[ .'\-][^\W\d_]+)*\.?$", re.UNICODE)
