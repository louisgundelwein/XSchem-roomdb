"""Stable refusal evidence, retaining the offending instance/geometry for each identity."""
import re


def diagnostic(message):
    # Lookup search paths and ROOM filename are runtime provenance. Keep the missing symbol.
    message = message.split(' (XSCHEM_LIBRARY_PATH ', 1)[0]
    message = re.sub(r'^ERR Cannot load ROOM: .*? \[\]: ', 'ERR ', message)
    # Graph content after flags=graph can contain arbitrary plotting expressions. The exact
    # rejected box coordinates and flag identify this unsupported object, before its contents.
    if 'Graph boxes are unsupported' in message:
        message = message.split('{flags=graph', 1)[0] + '{flags=graph'
    return message.strip()
