#!/usr/bin/env python3
"""yorijori Elasticsearch backup - runs on worker6, reads the swarm ES container (service yorijori_elasticsearch).

  es-backup.py backup                 read the index -> one .ndjson.gz file (read only)
  es-backup.py restore FILE NEWINDEX  load a file into a NEW index (refuses an existing one)
  es-backup.py test [FILE]            restore into a test index, compare with the file, delete the test index

File layout: line 1 = index settings + mapping (nori analyzer included),
             line 2.. = one recipe per line (_id, _version, _source).
ES has no port outside db_net, so every request is a curl run inside the ES container (docker exec).
The login is read there from /run/secrets/es_elastic_password; no password is stored here or logged.
"""
import datetime, glob, gzip, hashlib, json, os, subprocess, sys, time

SERVICE = "yorijori_elasticsearch"
URL = "http://localhost:9200"        # as seen from inside the ES container
INDEX = "yorijori.recipes"
TEST_INDEX = "restoretest-recipes"   # outside "yorijori.*", so the site and Grafana do not see it
HOME = os.path.expanduser("~")
OUT_DIR = f"{HOME}/Project/backup/es"
KEEP_DAYS = 7
BATCH = 500                          # small batches: the ES heap is only 1 GB

# printf is a shell builtin, so the password never shows up in the process list.
CURL = ("curl -sS --max-time 120 "
        "-K <(printf 'user = \"elastic:%s\"\\n' \"$(cat /run/secrets/es_elastic_password)\") "
        "-w '\\n%{http_code}' \"$@\"")
_cid = None


def container():
    """ID of the running ES container on this server (the name changes at every redeploy)."""
    global _cid
    if _cid is None:
        ids = subprocess.run(["docker", "ps", "-q", "-f", f"name=^{SERVICE}\\."],
                             capture_output=True, text=True, check=True).stdout.split()
        if len(ids) != 1:
            raise RuntimeError(f"expected 1 running {SERVICE} container on this server, found {len(ids)}")
        _cid = ids[0]
    return _cid


def es(method, path, body=None, ndjson=False):
    data = body if ndjson else (json.dumps(body).encode() if body is not None else None)
    ctype = "application/x-ndjson" if ndjson else "application/json"
    args = ["-X", method, "-H", f"Content-Type: {ctype}", URL + path]
    if data is not None:
        args += ["--data-binary", "@-"]
    p = subprocess.run(["docker", "exec", "-i", container(), "bash", "-c", CURL, "bash"] + args,
                       input=data or b"", capture_output=True, timeout=150)
    if p.returncode:
        raise RuntimeError(f"{method} {path} -> curl/docker exit {p.returncode} {p.stderr[:300]!r}")
    text, _, code = p.stdout.rpartition(b"\n")
    if not code.startswith(b"2"):
        raise RuntimeError(f"{method} {path} -> {code.decode()} {text[:300]!r}")
    return json.loads(text)

def log(text):
    line = f"{datetime.datetime.now():%F %T} {text}"
    print(line, flush=True)
    with open(f"{OUT_DIR}/backup.log", "a") as f:
        f.write(line + "\n")


def scan(index):
    """Yield every document from a frozen view (PIT), so writes during the backup do not mix in."""
    pit = es("POST", f"/{index}/_pit?keep_alive=2m")["id"]
    try:
        total, seen, after = None, 0, None
        while True:
            q = {"size": BATCH, "version": True, "pit": {"id": pit, "keep_alive": "2m"},
                 "sort": [{"_shard_doc": "asc"}], "track_total_hits": total is None}
            if after:
                q["search_after"] = after
            r = es("POST", "/_search", q)
            if r["timed_out"] or r["_shards"]["failed"]:
                raise RuntimeError("search returned partial results")
            pit = r["pit_id"]
            if total is None:
                total = r["hits"]["total"]["value"]
            hits = r["hits"]["hits"]
            if not hits:
                break
            yield from hits
            seen += len(hits)
            after = hits[-1]["sort"]
        if seen != total:
            raise RuntimeError(f"read {seen} documents but the index had {total}")
    finally:
        es("DELETE", "/_pit", {"id": pit})


def digest(source):
    return hashlib.sha256(json.dumps(source, sort_keys=True, ensure_ascii=False).encode()).digest()


def backup():
    start = time.time()
    s = es("GET", f"/{INDEX}/_settings")[INDEX]["settings"]["index"]
    settings = {k: s[k] for k in ("analysis", "number_of_shards", "number_of_replicas") if k in s}
    mappings = es("GET", f"/{INDEX}/_mapping")[INDEX]["mappings"]
    out = f"{OUT_DIR}/{INDEX}_{datetime.datetime.now():%Y%m%d_%H%M%S}.ndjson.gz"
    count = 0
    try:
        with gzip.open(out + ".tmp", "wt", encoding="utf-8", compresslevel=6) as f:
            f.write(json.dumps({"index": INDEX, "settings": settings, "mappings": mappings}) + "\n")
            for h in scan(INDEX):
                f.write(json.dumps({"_id": h["_id"], "_version": h["_version"], "_source": h["_source"]},
                                   ensure_ascii=False) + "\n")
                count += 1
        if count == 0:
            raise RuntimeError("index is empty, keeping the older backups")
        os.replace(out + ".tmp", out)       # only a complete file gets the final name
    finally:
        if os.path.exists(out + ".tmp"):
            os.remove(out + ".tmp")
    # Old files are deleted only after a new backup succeeded.
    for old in glob.glob(f"{OUT_DIR}/{INDEX}_*.ndjson.gz"):
        if time.time() - os.path.getmtime(old) > KEEP_DAYS * 86400:
            os.remove(old)
    log(f"OK backup {count} documents, {os.path.getsize(out) / 1048576:.0f}MB, {time.time() - start:.1f}s, {out}")


def restore(path, target):
    """Create a new index from the file. Returns {_id: hash of _source} of what the file holds."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        head = json.loads(f.readline())
        es("PUT", f"/{target}", {"settings": head["settings"], "mappings": head["mappings"]})  # 400 if it exists
        hashes, lines = {}, []

        def flush():
            if lines:
                r = es("POST", f"/{target}/_bulk", ("\n".join(lines) + "\n").encode(), ndjson=True)
                if r["errors"]:
                    bad = next(i["index"] for i in r["items"] if i["index"].get("error"))
                    raise RuntimeError(f"bulk error: {str(bad['error'])[:300]}")
                lines.clear()

        for row in f:
            d = json.loads(row)
            # Keep the original version, so Monstache can still apply newer changes on top.
            lines.append(json.dumps({"index": {"_id": d["_id"], "version": d["_version"],
                                               "version_type": "external"}}))
            lines.append(json.dumps(d["_source"], ensure_ascii=False))
            hashes[d["_id"]] = digest(d["_source"])
            if len(lines) >= BATCH * 2:
                flush()
        flush()
    es("POST", f"/{target}/_refresh")
    return hashes


def test(path):
    if TEST_INDEX in es("GET", "/_cat/indices?format=json&h=index&expand_wildcards=all").__str__():
        raise RuntimeError(f"{TEST_INDEX} already exists, look at it before running the test again")
    start = time.time()
    try:
        want = restore(path, TEST_INDEX)
        took = time.time() - start
        got = {h["_id"]: digest(h["_source"]) for h in scan(TEST_INDEX)}
        count = es("GET", f"/{TEST_INDEX}/_count")["count"]
        q = {"query": {"match": {"title": "볶음"}}}
        found = es("POST", f"/{TEST_INDEX}/_count", q)["count"]
        live = es("POST", f"/{INDEX}/_count", q)["count"]
        if got != want:
            raise RuntimeError(f"content differs: file {len(want)}, restored {len(got)}")
        log(f"OK restore-test {count} documents, contents identical to the file, restore {took:.1f}s, "
            f"title search '볶음': restored {found} / live {live}, {path}")
    finally:
        es("DELETE", f"/{TEST_INDEX}?ignore_unavailable=true")


if __name__ == "__main__":
    os.umask(0o077)
    os.makedirs(OUT_DIR, exist_ok=True)
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if cmd == "backup":
            backup()
        elif cmd == "restore" and len(sys.argv) == 4:
            log(f"OK restore {len(restore(sys.argv[2], sys.argv[3]))} documents into {sys.argv[3]}")
        elif cmd == "test":
            files = sorted(glob.glob(f"{OUT_DIR}/{INDEX}_*.ndjson.gz"))
            test(sys.argv[2] if len(sys.argv) > 2 else files[-1])
        else:
            sys.exit(__doc__)
    except Exception as e:
        log(f"FAIL {cmd}: {e}")
        sys.exit(1)
