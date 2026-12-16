#!/usr/bin/env python
"""
Convert a mysqldump of the forum database into SQL that loads the data into a
Postgres database where `manage.py migrate` has already created the schema.

The dump must be made with --hex-blob and --complete-insert:

    mysqldump --single-transaction --quick --skip-lock-tables --hex-blob \
        --complete-insert --default-character-set=utf8mb4 forum | gzip > forum.sql.gz

Usage:

    python mysql_dump_to_postgres.py forum.sql.gz | psql -v ON_ERROR_STOP=1 forum

Everything runs in one transaction: the target tables are truncated, loaded
with COPY, and the id sequences are set to MySQL's AUTO_INCREMENT counters.
The tables are vacuumed and analyzed afterwards.
Row counts are reported on stderr.
"""
import gzip
import re
import sys

# Tables that `migrate` populates itself, or that have no model anymore.
# Skipping content types and permissions is only safe as long as nothing
# refers to their ids, which is checked with MUST_BE_EMPTY.
SKIP_TABLES = {
    'django_migrations',
    'django_content_type',
    'auth_permission',
    'django_admin_log',
}
MUST_BE_EMPTY = {
    'auth_group_permissions',
    'auth_user_user_permissions',
    'django_admin_log',
}

CREATE_TABLE_RE = re.compile(r'^CREATE TABLE `(?P<table>[^`]+)` \($')
COLUMN_RE = re.compile(r'^  `(?P<name>[^`]+)` (?P<type>[a-z]+(?:\(\d+\))?)(?P<rest>.*)$')
AUTO_INCREMENT_RE = re.compile(r'\bAUTO_INCREMENT=(\d+)\b')
INSERT_RE = re.compile(r'^INSERT INTO `(?P<table>[^`]+)` \((?P<columns>[^)]*)\) VALUES ')

# A quoted string, a bare token (number, NULL, 0xHEX), or punctuation.
TOKEN_RE = re.compile(r"'[^'\\]*(?:\\.[^'\\]*)*'|[^',();\s]+|[(),;]", re.DOTALL)

MYSQL_ESCAPE_RE = re.compile(r'\\(.)', re.DOTALL)
MYSQL_ESCAPES = {'0': '\0', 'n': '\n', 'r': '\r', 't': '\t', 'b': '\b', 'Z': '\x1a'}

COPY_ESCAPE_RE = re.compile(r'[\\\n\r\t]')
COPY_ESCAPES = {'\\': '\\\\', '\n': '\\n', '\r': '\\r', '\t': '\\t'}


def log(*args):
    print(*args, file=sys.stderr)


def unescape_mysql_string(token):
    s = token[1:-1]
    if '\\' in s:
        s = MYSQL_ESCAPE_RE.sub(lambda m: MYSQL_ESCAPES.get(m.group(1), m.group(1)), s)
    return s


def copy_escape(s):
    return COPY_ESCAPE_RE.sub(lambda m: COPY_ESCAPES[m.group(0)], s)


class Table:
    def __init__(self, name):
        self.name = name
        self.column_types = {}
        self.auto_increment_column = None
        self.auto_increment = None
        self.rows = 0
        self.nul_characters_stripped = 0

    def convert(self, column, token):
        if token == 'NULL':
            return '\\N'

        column_type = self.column_types[column]

        if column_type == 'tinyint(1)':
            assert token in ('0', '1'), (self.name, column, token)
            return 't' if token == '1' else 'f'

        if column_type.startswith(('varbinary', 'binary', 'blob', 'longblob', 'mediumblob', 'tinyblob')):
            if token == "''":
                return '\\\\x'
            assert token.startswith('0x'), (self.name, column, token[:50])
            return '\\\\x' + token[2:]

        if token[0] != "'":
            return token

        s = unescape_mysql_string(token)

        if column_type.startswith(('datetime', 'timestamp', 'date')):
            assert not s.startswith('0000-00-00'), (self.name, column, s)
            return s

        if '\0' in s:
            # Postgres can't store NUL in text
            self.nul_characters_stripped += s.count('\0')
            s = s.replace('\0', '')

        return copy_escape(s)


def rows_of_insert(line, start):
    row = None
    for m in TOKEN_RE.finditer(line, start):
        token = m.group(0)
        if token == '(':
            assert row is None
            row = []
        elif token == ')':
            yield row
            row = None
        elif token in (',', ';'):
            pass
        else:
            row.append(token)
    assert row is None


def open_dump(path):
    opener = gzip.open if path.endswith('.gz') else open
    return opener(path, 'rt', encoding='utf-8', newline='\n')


def read_schema(lines):
    tables = {}
    current = None
    for line in lines:
        if line.startswith('INSERT INTO '):
            continue

        m = CREATE_TABLE_RE.match(line)
        if m:
            current = tables[m.group('table')] = Table(m.group('table'))
        elif current is not None:
            m = COLUMN_RE.match(line)
            if m:
                current.column_types[m.group('name')] = m.group('type')
                if 'AUTO_INCREMENT' in m.group('rest'):
                    current.auto_increment_column = m.group('name')
            elif line.startswith(')'):
                m = AUTO_INCREMENT_RE.search(line)
                if m:
                    current.auto_increment = int(m.group(1))
                current = None
    return tables


def convert(tables, lines, out):
    load_tables = [x for x in tables.values() if x.name not in SKIP_TABLES]
    assert load_tables, 'No tables found in the dump'

    out.write('BEGIN;\n')
    out.write("SET LOCAL TIME ZONE 'UTC';\n")
    out.write('SET CONSTRAINTS ALL DEFERRED;\n')
    out.write('TRUNCATE ' + ', '.join(f'"{x.name}"' for x in load_tables) + ';\n\n')

    copying = None  # the table we have an open COPY for

    for line in lines:
        if not line.startswith('INSERT INTO '):
            continue

        m = INSERT_RE.match(line)
        assert m, line[:200]
        table = tables[m.group('table')]
        columns = [x.strip().strip('`') for x in m.group('columns').split(',')]

        if table.name in MUST_BE_EMPTY:
            raise Exception(f'{table.name} has rows, which refer to ids in tables that are not imported')

        skip = table.name in SKIP_TABLES
        if not skip and copying is not table:
            if copying is not None:
                out.write('\\.\n\n')
            column_list = ', '.join(f'"{x}"' for x in columns)
            out.write(f'COPY "{table.name}" ({column_list}) FROM stdin;\n')
            copying = table

        for row in rows_of_insert(line, m.end()):
            assert len(row) == len(columns), (table.name, len(row), len(columns))
            table.rows += 1
            if not skip:
                out.write('\t'.join([table.convert(c, v) for c, v in zip(columns, row)]) + '\n')

    if copying is not None:
        out.write('\\.\n\n')

    for table in load_tables:
        if table.auto_increment_column:
            out.write(
                f"""SELECT setval(pg_get_serial_sequence('"{table.name}"', '{table.auto_increment_column}'), {table.auto_increment or 1}, false);\n"""
            )

    out.write('\nCOMMIT;\n\n')
    for table in load_tables:
        # VACUUM sets the visibility map, which index-only scans need to be fast
        out.write(f'VACUUM ANALYZE "{table.name}";\n')

    for table in tables.values():
        skipped = ' (not imported)' if table.name in SKIP_TABLES else ''
        log(f'{table.name}: {table.rows} rows{skipped}')
        if table.nul_characters_stripped:
            log(f'    stripped {table.nul_characters_stripped} NUL characters')


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)

    path = sys.argv[1]
    with open_dump(path) as f:
        tables = read_schema(f)
    with open_dump(path) as f:
        convert(tables, f, sys.stdout)


if __name__ == '__main__':
    main()
