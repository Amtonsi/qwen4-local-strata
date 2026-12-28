"""Omit only the redundant effort header on verified short, reasoning-off lookups."""
import hashlib
import struct

# tokenizer.chat_template string from Heretic IQ3_XXS. Never edit the GGUF.
DIGEST = 'fa5c7fb06ab489f810663114f507c0473460162d89721c3b6b85081a1b65da4f'
KEY = b'tokenizer.chat_template'
MARKER = struct.pack('<Q', len(KEY)) + KEY + struct.pack('<I', 8)


def wrap_header(source):
    start = source.index("{{- '<|im_start|>system\\n' + 'Reasoning effort is set to '")
    end_tag = "{{- '<|im_end|>\\n' -}}"
    end = source.index(end_tag, start) + len(end_tag)
    guard = ("{%- if not (strata_lookup is defined and strata_lookup == true "
             "and effort == 'off' and not tools and messages|length == 2 "
             "and messages[0].role == 'system' and messages[0].content == 'Без Markdown.' "
             "and messages[1].role == 'user') -%}")
    return source[:start] + guard + source[start:end] + '{%- endif -%}' + source[end:]


def read_template(weights):
    """Only accept the known length-prefixed GGUF value with its original digest."""
    try:
        with weights.open('rb') as f:
            data = f.read(16*1024*1024)
        if data[:4] != b'GGUF':
            return None
        start = data.index(MARKER)+len(MARKER)
        size, = struct.unpack_from('<Q', data, start)
        raw = data[start+8:start+8+size]
        if size != len(raw) or hashlib.sha256(raw).hexdigest() != DIGEST:
            return None
        return wrap_header(raw.decode('utf8'))
    except (ValueError, OSError, struct.error):
        return None
