import os
import sqlite3

from wpcompare.sqldump import iter_dump

BATCH = 1000


def _q(name):
    return '"' + name.replace('"', '""') + '"'


class Dump:
    def __init__(self, sql_path, conn, tables, prefix, siteurl):
        self.sql_path = sql_path
        self.conn = conn
        self.tables = tables
        self.prefix = prefix
        self.siteurl = siteurl

    @classmethod
    def load(cls, sql_path, db_path):
        sql_path = str(sql_path)
        if os.path.exists(db_path):
            os.remove(db_path)
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        tables = {}
        pending = {}

        def flush(name):
            rows = pending.pop(name, [])
            if rows:
                marks = ",".join("?" * (len(tables[name].columns) + 1))
                conn.executemany("INSERT INTO %s VALUES (%s)" % (_q(name), marks), rows)

        counters = {}
        for kind, item in iter_dump(sql_path):
            if kind == "table":
                tables[item.name] = item
                cols = ", ".join(_q(c) + " TEXT" for c in item.columns)
                conn.execute("CREATE TABLE %s (_ord INTEGER, %s)" % (_q(item.name), cols))
                counters[item.name] = 0
            else:
                name, row = item
                counters[name] += 1
                pending.setdefault(name, []).append([counters[name]] + row)
                if len(pending[name]) >= BATCH:
                    flush(name)
        for name in list(pending):
            flush(name)

        prefix = ""
        for name, t in tables.items():
            if name.endswith("options") and "option_name" in t.columns:
                prefix = name[: -len("options")]
                break
        by_base = {}
        for name, t in tables.items():
            base = name[len(prefix):] if name.startswith(prefix) else name
            conn.execute("ALTER TABLE %s RENAME TO %s" % (_q(name), _q(base)))
            if t.pk:
                conn.execute("CREATE INDEX %s ON %s (%s)" % (_q("pk_" + base), _q(base), ", ".join(_q(c) for c in t.pk)))
            by_base[base] = t
        conn.commit()
        d = cls(sql_path, conn, by_base, prefix, None)
        if "options" in by_base:
            r = d.find("options", {"option_name": "siteurl"})
            if r and r[0]["option_value"]:
                d.siteurl = r[0]["option_value"].rstrip("/")
        return d

    def full_name(self, base):
        return self.prefix + base

    def rows(self, base):
        cur = self.conn.execute("SELECT * FROM %s ORDER BY _ord" % _q(base))
        for r in cur:
            d = dict(r)
            del d["_ord"]
            yield d

    def find(self, base, where):
        keys = list(where)
        sql = "SELECT * FROM %s" % _q(base)
        if keys:
            sql += " WHERE " + " AND ".join(_q(k) + " = ?" for k in keys)
        sql += " ORDER BY _ord"
        out = []
        for r in self.conn.execute(sql, [where[k] for k in keys]):
            d = dict(r)
            del d["_ord"]
            out.append(d)
        return out

    def max_id(self, base, col):
        sql = "SELECT COALESCE(MAX(CAST(%s AS INTEGER)), 0) FROM %s" % (_q(col), _q(base))
        return self.conn.execute(sql).fetchone()[0]
