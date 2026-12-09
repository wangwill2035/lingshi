# -*- coding: utf-8 -*-
"""双跑对比：本地原机 SQLite  vs  114 MySQL，逐表核对两份账是否一致。

口令不写进代码，读环境变量：
    MHXY_114_PW   114 SSH 密码
    MHXY_DB_PW    114 MySQL(mhxy) 密码
用法(PowerShell):
    $env:MHXY_114_PW="****"; $env:MHXY_DB_PW="****"
    python scripts/compare_dual.py
"""
import os, sys, sqlite3, json, datetime

try:
    import paramiko
except ImportError:
    print("缺少 paramiko"); sys.exit(1)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "mhxy.db")
HOST = "192.168.0.114"; SSH_USER = "wangwill"
DB_NAME = "mhxy"; DB_USER = "mhxy"
today = datetime.date.today().isoformat()

ID_T = ["cash_log", "cost_history", "in_detail", "out_detail",
        "pending_scan", "price_history", "sale_detail", "scan_log"]
NAME_T = ["category", "onsale", "price", "storage"]

ssh_pw = os.environ.get("MHXY_114_PW", "")
db_pw = os.environ.get("MHXY_DB_PW", "")
if not ssh_pw or not db_pw:
    print("未设置 MHXY_114_PW / MHXY_DB_PW"); sys.exit(1)

def norm(v):
    try:
        return round(float(v), 4)
    except (TypeError, ValueError):
        return v

# ---- 本地 SQLite ----
con = sqlite3.connect(DB); con.row_factory = sqlite3.Row; cur = con.cursor()
def sq(q, p=()): return cur.execute(q, p).fetchall()
src = {"tables": {}, "snap": {}, "today_sale": {}, "today_cash": {}, "recent": []}
for t in ID_T + NAME_T:
    rows = sq(f"SELECT * FROM {t}")
    info = {"rows": len(rows)}
    if t in ID_T:
        info["maxid"] = sq(f"SELECT MAX(id) m FROM {t}")[0]["m"]
    src["tables"][t] = info
    if t in NAME_T:
        src["snap"][t] = [dict(r) for r in rows]
s = sq("SELECT COALESCE(SUM(qty),0) q,COALESCE(SUM(amount),0) a FROM sale_detail WHERE biz_date=?", (today,))[0]
src["today_sale"] = {"qty": float(s["qty"]), "amount": float(s["a"])}
c = sq("SELECT COUNT(*) n,COALESCE(SUM(amount),0) a FROM cash_log WHERE biz_date=?", (today,))[0]
src["today_cash"] = {"n": c["n"], "amount": float(c["a"])}
src["recent"] = [{"biz_date": r["biz_date"], "n": r["n"], "qty": float(r["qty"]), "amount": float(r["a"])}
                 for r in sq("SELECT biz_date,COUNT(*) n,COALESCE(SUM(qty),0) q,COALESCE(SUM(amount),0) a FROM sale_detail GROUP BY biz_date ORDER BY biz_date DESC LIMIT 8")]
con.close()

# ---- 114 MySQL（经 SSH 在远端本机查询）----
cli = paramiko.SSHClient(); cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
cli.connect(HOST, port=22, username=SSH_USER, password=ssh_pw, timeout=15)
def mysql(sql):
    i, o, e = cli.exec_command(f"MYSQL_PWD={db_pw} mysql -h127.0.0.1 -u{DB_USER} {DB_NAME}", timeout=60)
    i.write(sql); i.channel.shutdown_write()
    return o.read().decode("utf-8", "replace").strip(), e.read().decode("utf-8", "replace").strip()
def mrows(sql):
    out, _ = mysql(sql); lines = [l for l in out.splitlines() if l.strip()]
    if not lines: return []
    h = lines[0].split("\t"); return [dict(zip(h, l.split("\t"))) for l in lines[1:]]
dst = {"tables": {}, "snap": {}, "today_sale": {}, "today_cash": {}, "recent": []}
for t in ID_T + NAME_T:
    r = mrows(f"SELECT COUNT(*) r{',MAX(id) m' if t in ID_T else ''} FROM {t};")[0]
    info = {"rows": int(r["r"])}
    if t in ID_T: info["maxid"] = None if r["m"] == "NULL" else int(r["m"])
    dst["tables"][t] = info
    if t in NAME_T:
        dst["snap"][t] = mrows(f"SELECT * FROM {t} ORDER BY name;")
r = mrows("SELECT COALESCE(SUM(qty),0) q,COALESCE(SUM(amount),0) a FROM sale_detail WHERE biz_date='%s';" % today)[0]
dst["today_sale"] = {"qty": float(r["qty"]), "amount": float(r["a"])}
r = mrows("SELECT COUNT(*) n,COALESCE(SUM(amount),0) a FROM cash_log WHERE biz_date='%s';" % today)[0]
dst["today_cash"] = {"n": int(r["n"]), "amount": float(r["a"])}
dst["recent"] = [{"biz_date": x["biz_date"], "n": int(x["n"]), "qty": float(x["qty"]), "amount": float(x["a"])}
                 for x in mrows("SELECT biz_date,COUNT(*) n,COALESCE(SUM(qty),0) q,COALESCE(SUM(amount),0) a FROM sale_detail GROUP BY biz_date ORDER BY biz_date DESC LIMIT 8;")]
cli.close()

# ---- diff ----
issues = []
print("== 表行数/末id ==")
for t in ID_T + NAME_T:
    a, b = src["tables"][t], dst["tables"][t]
    flag = "" if a["rows"] == b["rows"] else "  <<< ROW DIFF"
    if t in ID_T and a["maxid"] != b["maxid"]: flag += "  <<< MAXID DIFF"
    if flag: issues.append((t, "rows/maxid", a, b))
    print(f"{t:14s} SQLite rows={a['rows']:5d} maxid={a.get('maxid')} | MySQL rows={b['rows']:5d} maxid={b.get('maxid')}{flag}")

print("\n== 快照表(库存/在售/挂牌/品类) ==")
for t in NAME_T:
    sa = {r["name"]: r for r in src["snap"][t]}; db = {r["name"]: r for r in dst["snap"][t]}
    for n in sorted(set(sa) | set(db)):
        x, y = sa.get(n), db.get(n)
        if not x or not y:
            issues.append((t, n, "missing", bool(x), bool(y))); print(f"{t} {n} MISSING src={bool(x)} dst={bool(y)}"); continue
        diffs = {k: (norm(x.get(k)), norm(y.get(k))) for k in set(x) | set(y) if norm(x.get(k)) != norm(y.get(k))}
        if diffs: issues.append((t, n, diffs)); print(f"{t} {n} DIFF {diffs}")

sale_diff = norm(src["today_sale"]["amount"]) != norm(dst["today_sale"]["amount"]) or norm(src["today_sale"]["qty"]) != norm(dst["today_sale"]["qty"])
cash_diff = norm(src["today_cash"]["amount"]) != norm(dst["today_cash"]["amount"]) or src["today_cash"]["n"] != dst["today_cash"]["n"]
print("今日销售", src["today_sale"], dst["today_sale"], "DIFF" if sale_diff else "一致")
print("今日回款", src["today_cash"], dst["today_cash"], "DIFF" if cash_diff else "一致")
if sale_diff: issues.append(("today_sale", src["today_sale"], dst["today_sale"]))
if cash_diff: issues.append(("today_cash", src["today_cash"], dst["today_cash"]))
print("\n近8日 SQLite:", [(x["biz_date"], x["n"], x["qty"], x["amount"]) for x in src["recent"]])
print("近8日 MySQL :", [(x["biz_date"], x["n"], x["qty"], x["amount"]) for x in dst["recent"]])

if src["recent"] != dst["recent"]:
    issues.append(("recent", "近8日销售", src["recent"], dst["recent"]))

print("\n=== 对比结果:", "两份一致 ALL OK" if not issues else f"发现 {len(issues)} 处差异", "===")
sys.exit(1 if issues else 0)
