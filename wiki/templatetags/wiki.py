from django import template
from django.utils.safestring import mark_safe
from pyparsing import QuotedString, Literal, Char, printables

register = template.Library()


def nil_parse_action(start, length, tokens):
    return ''


def wiki_link_parse_action(start, length, tokens):
    title = tokens[0].replace('"', '&quot;')
    if ';' in title:
        context, _, title = title.partition(';')
        if '://' in context:
            return f'<a href="{context}">{title}</a>'
        else:

            return f'<a href="/wiki/{context}/{title}/">{title}</a>'
    else:
        return f'<a href="../{title}/">{tokens[0]}</a>'


link = QuotedString("[", end_quote_char="]").set_parse_action(wiki_link_parse_action)


def wiki_quote_parse_action(start, length, tokens):
    return f'<blockquote>{tokens[0]}</blockquote>'


quote = QuotedString('{quote}', end_quote_char='{quote}').set_parse_action(wiki_quote_parse_action)


def wiki_bold_parse_action(start, length, tokens):
    return f'<b>{tokens[0]}</b>'


bold = QuotedString('**', end_quote_char='**').set_parse_action(wiki_bold_parse_action)


def wiki_italic_parse_action(start, length, tokens):
    return f'<i>{tokens[0]}</i>'


italic = QuotedString('~~', end_quote_char='~~').set_parse_action(wiki_italic_parse_action)


def wiki_underline_parse_action(start, length, tokens):
    return f'<u>{tokens[0]}</u>'


underline = QuotedString('__', end_quote_char='__').set_parse_action(wiki_underline_parse_action)


def literal_parse_action(start, length, tokens):
    return tokens[0]


literal = Literal('\\').set_parse_action(nil_parse_action) + Char(printables).set_parse_action(literal_parse_action)

divider = Literal('{divider}').set_parse_action(lambda start, length, tokens: '<hr>')

wikiMarkup = literal | link | quote | bold | italic | underline | divider


def wiki_render(s):
    return mark_safe(wikiMarkup.transform_string(s))


@register.filter
def wiki(value):
    return wiki_render(value)
