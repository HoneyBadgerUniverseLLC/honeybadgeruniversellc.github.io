"""Send stable public HBU releases to the channel-scoped Discord webhook."""
import base64
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request

ORG = "HoneyBadgerUniverseLLC"
PERSONAL = "James-HoneyBadger/Project_Brassyn"
REPO = ORG + "/honeybadgeruniversellc.github.io"
BRANCH = "discord-release-state"
FILE = ".release-announcements.json"
CUTOFF = "2026-12-25T18:14:00Z"
CHANNEL = "1586082178905677875"
GUILD = "1586082076552204440"


def gh(path, verb="GET", body=None, paginate=False):
    args = ["gh", "api", "--method", verb, path]
    if paginate:
        args += ["--paginate", "--slurp"]
    if body is not None:
        args += ["--input", "-"]
    result = subprocess.run(args, input=json.dumps(body) if body is not None else None,
                            text=True, capture_output=True, check=False)
    if result.returncode:
        raise RuntimeError("GitHub request failed: " + path)
    data = json.loads(result.stdout)
    return [item for page in data for item in page] if paginate else data


def stable_candidates(releases, seen):
    """A published tag is a unique identity, even if its notes are edited."""
    return sorted((r for r in releases if not r.get("draft")
                   and not r.get("prerelease") and r.get("published_at")
                   and r["published_at"] > CUTOFF
                   and r["key"] not in seen),
                  key=lambda r: (r["published_at"], r["key"]))


def collect():
    org_repos = gh("orgs/" + ORG + "/repos?type=public&per_page=100", paginate=True)
    repos = sorted({r["full_name"] for r in org_repos
                    if not r["private"] and r["full_name"].startswith(ORG + "/")}
                   | {PERSONAL})
    results = []
    for repo in repos:
        metadata = gh("repos/" + repo)
        if metadata["private"] or metadata["full_name"] != repo:
            continue
        for release in gh("repos/" + repo + "/releases?per_page=100", paginate=True):
            url = release.get("html_url", "")
            if not url.startswith("https://github.com/" + repo + "/releases/tag/"):
                continue
            release.update(repo=repo, key=repo + "@" + release["tag_name"])
            results.append(release)
    print(f"Checked {len(repos)} repositories and {len(results)} release records.", flush=True)
    return results


def read_state():
    entry = gh(f"repos/{REPO}/contents/{FILE}?ref={BRANCH}")
    return json.loads(base64.b64decode(entry["content"])), entry["sha"]


def save_state(state, sha):
    entry = gh(f"repos/{REPO}/contents/{FILE}", "PUT", {
        "message": "Record Discord release delivery state",
        "branch": BRANCH, "sha": sha,
        "content": base64.b64encode(json.dumps(state, indent=2, sort_keys=True).encode()).decode()
    })
    return entry["content"]["sha"]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def discord_request(url, payload=None):
    # Never log the webhook URL, server body, or exception containing the secret.
    req = urllib.request.Request(url, data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"Content-Type": "application/json", "User-Agent": "HBU-Release-Announcer/1.0"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=25) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Discord HTTP {exc.code}") from None
    except Exception:
        raise RuntimeError("Discord request failed (delivery may be uncertain)") from None


def message(release):
    name = (release.get("name") or release["tag_name"]).replace("@", "＠").replace("\n", " ")[:160]
    lines = []
    for line in (release.get("body") or "").splitlines():
        line = line.strip()
        if re.match(r"^[-*+]\s+", line):
            line = re.sub(r"^[-*+]\s+", "", line)
            if line and not line.startswith(("<", "http", "![", "[")):
                lines.append(line.replace("@", "＠")[:240])
        if len(lines) == 3:
            break
    intro = "Personal, noncommercial project." if release["repo"] == PERSONAL else "Honey Badger Universe public release."
    return {"content": f"**{name}**\n{release['repo'].split('/')[-1]} · {release['tag_name'].replace('@', '＠')}\n{intro}\n"
            + ("\n".join("• " + line for line in lines) + "\n\n" if lines else "\n")
            + release["html_url"], "allowed_mentions": {"parse": []}}


def deliver(releases, state, save, send):
    seen = state["seen"]
    if any(v["status"] == "reserved" for v in seen.values()):
        raise RuntimeError("Unresolved delivery reservation: inspect Discord before recovery.")
    pending = stable_candidates(releases, seen)
    sent_count = 0
    for release in pending:
        key = release["key"]
        if key in seen:
            continue
        # Commit reservation BEFORE sending. A crash or ambiguous network error
        # fails closed; never automatically retry a potentially published post.
        seen[key] = {"status": "reserved", "url": release["html_url"]}
        save(state)
        result = send(message(release))
        if str(result.get("channel_id")) != CHANNEL or not result.get("id"):
            raise RuntimeError("Discord response did not confirm delivery to HBU announcements")
        seen[key].update(status="sent", message_id=str(result["id"]))
        save(state)
        sent_count += 1
        print("ANNOUNCED " + release["html_url"] + " message_id=" + str(result["id"]), flush=True)
    print(f"New announcements: {sent_count}", flush=True)
    return sent_count


def main():
    webhook = os.environ.get("HBU_DISCORD_RELEASE_WEBHOOK", "")
    if not re.fullmatch(r"https://discord\.com/api/webhooks/[0-9]+/[A-Za-z0-9_-]+", webhook):
        raise RuntimeError("Invalid or missing webhook secret")
    info = discord_request(webhook)
    if str(info.get("channel_id")) != CHANNEL or str(info.get("guild_id")) != GUILD:
        raise RuntimeError("Webhook scope mismatch: returned channel_id=" + str(info.get("channel_id")) + "; guild_id=" + str(info.get("guild_id")) + "; expected channel_id=" + CHANNEL)
    print("Discord webhook authenticated; correct channel verified.", flush=True)
    state, sha = read_state()
    if state.get("cutoff") != CUTOFF or not isinstance(state.get("seen"), dict):
        raise RuntimeError("Unexpected state ledger schema")
    def save(updated):
        nonlocal sha
        sha = save_state(updated, sha)
    deliver(collect(), state, save, lambda payload: discord_request(webhook + "?wait=true", payload))


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print(str(exc), flush=True)
        raise SystemExit(1) from None

