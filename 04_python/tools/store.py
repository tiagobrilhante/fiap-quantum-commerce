"""Persistencia local (SQLite): cupons emitidos, pedidos de aprovacao e trilha de auditoria.

A API nao tem endpoint de cupom (slide 14), entao o cupom e gerado e guardado aqui,
sempre ligado a um order_id e a uma Idempotency-Key.
"""
import json
import sqlite3
from datetime import datetime, timezone

from config import settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cupons (
  idem_key TEXT PRIMARY KEY, order_id TEXT, percentual REAL, valor REAL,
  coupon_code TEXT, risco TEXT, approval_ids TEXT, criado_em TEXT);
CREATE TABLE IF NOT EXISTS pedidos_aprovacao (
  idem_key TEXT PRIMARY KEY, order_id TEXT, percentual REAL, valor REAL,
  risco TEXT, approval_ids TEXT, status TEXT, criado_em TEXT);
CREATE TABLE IF NOT EXISTS auditoria (
  id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT, quem TEXT, o_que TEXT,
  por_que TEXT, resultado TEXT, order_id TEXT);
"""


def agora() -> datetime:
    return datetime.now(timezone.utc)


def _con() -> sqlite3.Connection:
    con = sqlite3.connect(settings.db_path)
    con.row_factory = sqlite3.Row
    con.executescript(_SCHEMA)
    return con


def _row(r):
    if r is None:
        return None
    d = dict(r)
    if "approval_ids" in d:
        d["approval_ids"] = json.loads(d["approval_ids"] or "[]")
    return d


def get_cupom(idem_key: str) -> dict | None:
    with _con() as con:
        return _row(con.execute("SELECT * FROM cupons WHERE idem_key=?", (idem_key,)).fetchone())


def salvar_cupom(idem_key, order_id, percentual, valor, coupon_code, risco, approval_ids) -> None:
    with _con() as con:
        con.execute("INSERT OR IGNORE INTO cupons VALUES (?,?,?,?,?,?,?,?)",
                    (idem_key, order_id, percentual, valor, coupon_code, risco,
                     json.dumps(approval_ids), agora().isoformat()))


def get_pedido(idem_key: str) -> dict | None:
    with _con() as con:
        return _row(con.execute("SELECT * FROM pedidos_aprovacao WHERE idem_key=?", (idem_key,)).fetchone())


def salvar_pedido(idem_key, order_id, percentual, valor, risco, approval_ids, criado_em: datetime) -> None:
    with _con() as con:
        con.execute("INSERT OR REPLACE INTO pedidos_aprovacao VALUES (?,?,?,?,?,?,?,?)",
                    (idem_key, order_id, percentual, valor, risco, json.dumps(approval_ids),
                     "pending", criado_em.isoformat()))


def marcar_pedido(idem_key: str, status: str) -> None:
    with _con() as con:
        con.execute("UPDATE pedidos_aprovacao SET status=? WHERE idem_key=?", (status, idem_key))


def auditar(quem: str, o_que: str, por_que: str, resultado: str, order_id: str = "") -> None:
    """Cinco campos por decisao (slide 11): quem, quando, o que, por que e resultado."""
    with _con() as con:
        con.execute("INSERT INTO auditoria (quando, quem, o_que, por_que, resultado, order_id) VALUES (?,?,?,?,?,?)",
                    (agora().isoformat(), quem, o_que, por_que, resultado, order_id))


def trilha(order_id: str | None = None) -> list[dict]:
    with _con() as con:
        if order_id:
            rows = con.execute("SELECT * FROM auditoria WHERE order_id=? ORDER BY id", (order_id,)).fetchall()
        else:
            rows = con.execute("SELECT * FROM auditoria ORDER BY id").fetchall()
        return [dict(r) for r in rows]


def contar_cupons(order_id: str | None = None) -> int:
    with _con() as con:
        if order_id:
            return con.execute("SELECT COUNT(*) FROM cupons WHERE order_id=?", (order_id,)).fetchone()[0]
        return con.execute("SELECT COUNT(*) FROM cupons").fetchone()[0]
