"""Small UTF-8 PO -> GNU MO compiler for local development without gettext.
Handles contexts, plurals, multiline strings, fuzzy and obsolete messages.
Not a replacement for GNU msgfmt --check-format.
"""
import ast
import re
import struct

FIELD = re.compile(r'(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)\s+(".*")$')
QUOTED = re.compile(r'"(?:[^"\\]|\\(?:[abfnrtv\\"?]|[0-7]{1,3}|x[0-9a-fA-F]{1,2}))*"$')


def compile_po(path):
    entries, entry, flags = [], {}, set()
    field = None
    line = 0

    def fail(message):
        raise ValueError(f'{path.name}:{line}: {message}')

    def flush():
        nonlocal entry, flags, field
        if entry:
            if 'msgid' not in entry or not any(k.startswith('msgstr') for k in entry):
                fail('Incomplete PO entry')
            entries.append((entry, flags, line))
        entry, flags, field = {}, set(), None

    def unquote(value):
        if not QUOTED.fullmatch(value):
            fail('Invalid quoted string or unsupported escape')
        # Python and PO share these C escapes (except \\?, which PO treats as ?).
        value = re.sub(r'(?<!\\)(?:\\\\)*\\\?', lambda m: m.group()[:-2] + '?', value)
        try:
            result = ast.literal_eval(value)
        except (ValueError, SyntaxError) as exc:
            fail(str(exc))
        if '\x00' in result or '\x04' in result:
            fail('Reserved NUL or context separator in message')
        return result

    for line, raw in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        text = raw.strip()
        if not text:
            if entry:
                flush()
            continue
        if text.startswith('#'):
            if entry:
                flush()
            if text.startswith('#,'):
                flags.update(v.strip() for v in text[2:].split(','))
            if text.startswith('#~'):
                flags.clear()
            continue
        match = FIELD.fullmatch(text)
        if match:
            name, value = match.groups()
            if name in ('msgctxt', 'msgid') and 'msgid' in entry:
                flush()
            if name in entry:
                fail(f'Duplicate {name}')
            if (name == 'msgctxt' and entry or name == 'msgid_plural' and ('msgid' not in entry or any(k.startswith('msgstr') for k in entry)) or name.startswith('msgstr') and 'msgid' not in entry):
                fail(f'Unexpected {name}')
            entry[name] = unquote(value)
            field = name
        elif text.startswith('"') and field:
            entry[field] += unquote(text)
        else:
            fail('Unrecognized PO syntax')
    flush()
    headers = [e for e, f, _ in entries if e.get('msgid') == '' and 'msgctxt' not in e and 'msgid_plural' not in e]
    if len(headers) != 1 or 'msgstr' not in headers[0]:
        fail('Expected one catalog header')
    header = headers[0]['msgstr']
    if not re.search(r'charset\s*=\s*UTF-8\b', header, re.I):
        fail('Only UTF-8 PO files are supported without GNU gettext')
    plural = re.search(r'\bnplurals\s*=\s*(\d+)\s*;', header)
    nplurals = int(plural.group(1)) if plural else 0
    if nplurals > 100:
        fail('Invalid plural count')
    catalog, seen = {}, set()
    for e, f, line in entries:
        singular = e['msgid']
        key = (e['msgctxt'] + '\x04' if 'msgctxt' in e else '') + singular
        if key in seen:
            fail(f'Duplicate message {singular!r}')
        seen.add(key)
        forms = {k for k in e if k.startswith('msgstr')}
        if 'msgid_plural' in e:
            expected = {f'msgstr[{i}]' for i in range(nplurals)}
            if not nplurals or forms != expected or not singular or not e['msgid_plural']:
                fail('Plural entry does not match nplurals')
            key += '\x00' + e['msgid_plural']
            values = [e[f'msgstr[{i}]'] for i in range(nplurals)]
            if not any(values):
                continue
            translation = '\x00'.join(values)
        else:
            if forms != {'msgstr'}:
                fail('Expected singular msgstr')
            translation = e['msgstr']
        if key != '' and ('fuzzy' in f or not translation):
            continue
        catalog[key.encode('utf-8')] = translation.encode('utf-8')
    keys = sorted(catalog)
    count = len(keys)
    start = 28 + 16 * count
    originals = b''.join(k + b'\x00' for k in keys)
    translations = b''.join(catalog[k] + b'\x00' for k in keys)
    offsets = []
    for values, offset in ((keys, start), ([catalog[k] for k in keys], start + len(originals))):
        for value in values:
            offsets.append(struct.pack('<2I', len(value), offset))
            offset += len(value) + 1
    return struct.pack('<7I', 0x950412de, 0, count, 28, 28 + 8 * count, 0, 0) + b''.join(offsets) + originals + translations
