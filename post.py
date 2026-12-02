"""Cloud poster (GitHub Actions). GitHub's cron never fires on this account (2026-12-03), so this run stays up:
every 5 min it re-reads the queue, posts each entry at its slot to Instagram + Facebook, and before the 6 h job
limit it starts a fresh copy of itself (workflow_dispatch). It stops when nothing is left to post; the Mac starts it
again after each nightly export. Posting code is the Mac's own meta_publish.py, downloaded from the release.
Writes done-<clip>.json to the release; the Mac's meta_publish.py sync pulls those back."""
import datetime as dt, json, os, subprocess, sys, time, types
from pathlib import Path

TAG, W = "slots", Path("w")
W.mkdir(exist_ok=True)
gh = lambda *a, check=False: subprocess.run(["gh", *a], capture_output=True, text=True, check=check)
sys.modules["ytupload"] = types.ModuleType("ytupload")  # only needed for the Mac's ledger, not for posting
sys.path.insert(0, str(W))
gh("release", "download", TAG, "-p", "meta_publish.py", "-D", str(W), "--clobber", check=True)
import meta_publish as M
M.notify = lambda *a, **k: None
d = {k: os.environ[k] for k in ("META_PAGE_ID", "META_PAGE_TOKEN", "META_IG_ID")}
late = dt.timedelta(minutes=int(os.environ.get("LATE_MIN", "90")))
t0, LIFE = time.time(), int(os.environ.get("LIFE_S") or 5 * 3600 + 20 * 60)  # job limit is 6 h; LIFE_S only for tests
failed = False


def tick():
    """Post what is due now; return the entries still waiting for a future slot."""
    global failed
    for f in W.glob("done-*.json"): f.unlink()
    gh("release", "download", TAG, "-p", "manifest.json", "-p", "done-*.json", "-D", str(W), "--clobber")
    now, waiting = dt.datetime.now(M.IST), []
    for e in json.loads((W / "manifest.json").read_text()):
        when = dt.datetime.fromisoformat(e["when"]); cid = e["clip_id"]
        if when - dt.timedelta(minutes=3) > now: waiting.append(e); continue
        if now > when + late: continue
        done_f = W / f"done-{cid}.json"
        rec = json.loads(done_f.read_text()) if done_f.exists() else {"slot": e["slot"], "at": now.isoformat()}
        for key, fn, suf in (("instagram", M.ig_publish, "_IG.mp4"), ("facebook", M.fb_publish, "_FB.mp4")):
            if (rec.get(key) or {}).get("id") or rec.get(key + "_error"): continue  # live, or failed once: never retry blind
            if key == "instagram" and e.get("ig") is False: continue  # Facebook-only clip (IG capped at 4/day)
            try:
                gh("release", "download", TAG, "-p", cid + suf, "-D", str(W), "--clobber", check=True)
                pid, link = fn(d, W / (cid + suf), e["caption"])
                rec[key] = {"id": pid, "url": link}; M.log(f"{key} OK {cid} {link or pid}")
            except Exception as ex:
                rec[key + "_error"] = str(ex)[:300]; failed = True; M.log(f"{key} FAIL {cid}: {ex}")
            done_f.write_text(json.dumps(rec, indent=1))
            gh("release", "upload", TAG, str(done_f), "--clobber", check=True)  # record each platform: no double posts
    return waiting


while True:
    waiting = tick()
    if not waiting: M.log("queue empty, stopping"); break
    if time.time() - t0 > LIFE:
        gh("workflow", "run", "post.yml", check=True); M.log("handing over to a fresh run"); break
    time.sleep(300)
sys.exit(1 if failed else 0)  # a red run = GitHub emails the owner
