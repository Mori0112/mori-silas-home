"""Independent temporary inbox process. Never opens the Home datastore."""
import hashlib
import hmac
import json
import os
import sqlite3
import sys


def encoded(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def main():
    envelope = json.loads(sys.stdin.buffer.read(131072))
    wire = bytes.fromhex(envelope["wire"]); request = json.loads(wire)
    db = sqlite3.connect(envelope["database"], isolation_level=None)
    db.execute("CREATE TABLE IF NOT EXISTS identity(value TEXT PRIMARY KEY) WITHOUT ROWID")
    db.execute("INSERT OR IGNORE INTO identity VALUES(?)", (request["provider"],))
    assert db.execute("SELECT value FROM identity").fetchall() == [(request["provider"],)]
    db.execute("CREATE TABLE IF NOT EXISTS operations(id TEXT PRIMARY KEY, payload TEXT NOT NULL, rejected INTEGER NOT NULL) WITHOUT ROWID")
    db.execute("CREATE TABLE IF NOT EXISTS effects(id TEXT PRIMARY KEY REFERENCES operations(id), content TEXT) WITHOUT ROWID")
    db.execute("CREATE TABLE IF NOT EXISTS deliveries(id TEXT PRIMARY KEY REFERENCES effects(id)) WITHOUT ROWID")
    db.execute("CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY, request BLOB NOT NULL, response BLOB) WITHOUT ROWID")
    body = encoded({k:request[k] for k in ("action", "operation", "target", "content")})
    fingerprint = hashlib.sha256(body).hexdigest()
    previous = db.execute("SELECT payload,rejected FROM operations WHERE id=?", (request["action"],)).fetchone()
    assert previous is None or previous[0] == fingerprint, "Stable operation payload conflict"
    db.execute("INSERT INTO calls VALUES(?,?,NULL)", (request["call"],wire))
    if request["mode"] == "dispatch":
        db.execute("INSERT OR IGNORE INTO operations VALUES(?,?,?)", (request["action"],fingerprint,int(envelope["reject"])))
        assert db.execute("SELECT payload FROM operations WHERE id=?",(request["action"],)).fetchone()[0] == fingerprint
        if envelope["exit_after"] == "accepted": os._exit(23)
        rejected = db.execute("SELECT rejected FROM operations WHERE id=?", (request["action"],)).fetchone()[0]
        if not rejected:
            db.execute("INSERT OR IGNORE INTO effects VALUES(?,?)", (request["action"],request["content"]))
            if envelope["exit_after"] == "effect": os._exit(23)
            db.execute("INSERT OR IGNORE INTO deliveries VALUES(?)", (request["action"],))
            if envelope["exit_after"] == "delivered": os._exit(23)
    op = db.execute("SELECT rejected FROM operations WHERE id=?", (request["action"],)).fetchone()
    response = encoded(dict(provider=request["provider"],call=request["call"],action=request["action"],accepted=op is not None,
        effect=db.execute("SELECT 1 FROM effects WHERE id=?",(request["action"],)).fetchone() is not None,
        delivered=db.execute("SELECT 1 FROM deliveries WHERE id=?",(request["action"],)).fetchone() is not None,
        terminal_absent=bool(op and op[0])))
    assert len(response) <= request["output_limit"], "Fixture preflight output bound"
    db.execute("UPDATE calls SET response=? WHERE id=?", (response,request["call"]))
    signature = hmac.new(bytes.fromhex(envelope["key"]),wire+b"\0"+response,hashlib.sha256).hexdigest()
    db.close()
    sys.stdout.buffer.write(encoded(dict(response=response.hex(),signature=signature)))


if __name__ == "__main__":
    main()
