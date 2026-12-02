"""Cloud poster (GitHub Actions). Posts each manifest entry to Instagram + Facebook at its slot,
using the Mac's own meta_publish.py (downloaded from the release) so the posting code lives in one place.
Writes done-<clip>.json to the release; the Mac's meta_publish.py sync pulls those back."""
import datetime as dt, json, os, subprocess, sys, types
from pathlib import Path

TAG, W = "slots", Path("w")
W.mkdir(exist_ok=True)
gh = lambda *a, check=True: subprocess.run(["gh", *a], capture_output=True, text=True, check=check)
gh("release", "download", TAG, "-p", "manifest.json", "-p", "meta_publish.py", "-p", "done-*.json", "-D", str(W), "--clobber", check=False)
sys.modules["ytupload"] = types.ModuleType("ytupload")  # only needed for the Mac's ledger, not for posting
sys.path.insert(0, str(W))
import meta_publish as M
M.notify = lambda *a, **k: None
d = {k: os.environ[k] for k in ("META_PAGE_ID", "META_PAGE_TOKEN", "META_IG_ID")}
now, late = dt.datetime.now(M.IST), dt.timedelta(minutes=int(os.environ.get("LATE_MIN", "90")))
failed = False
for e in json.loads((W / "manifest.json").read_text()):
    when = dt.datetime.fromisoformat(e["when"])
    if not (when - dt.timedelta(minutes=3) <= now <= when + late): continue
    cid = e["clip_id"]; done_f = W / f"done-{cid}.json"
    rec = json.loads(done_f.read_text()) if done_f.exists() else {"slot": e["slot"], "at": now.isoformat()}
    for key, fn, suf in (("instagram", M.ig_publish, "_IG.mp4"), ("facebook", M.fb_publish, "_FB.mp4")):
        if (rec.get(key) or {}).get("id"): continue  # already live from an earlier run
        if key == "instagram" and e.get("ig") is False: continue  # Facebook-only clip (IG capped at 4/day)
        try:
            gh("release", "download", TAG, "-p", cid + suf, "-D", str(W), "--clobber", check=False)
            pid, link = fn(d, W / (cid + suf), e["caption"])
            rec[key] = {"id": pid, "url": link}; rec.pop(key + "_error", None); M.log(f"{key} OK {cid} {link or pid}")
        except Exception as ex:
            rec[key + "_error"] = str(ex)[:300]; failed = True; M.log(f"{key} FAIL {cid}: {ex}")
        done_f.write_text(json.dumps(rec, indent=1))
        gh("release", "upload", TAG, str(done_f), "--clobber")  # record after each platform: a rerun never double-posts
sys.exit(1 if failed else 0)  # a red run = GitHub emails the owner
