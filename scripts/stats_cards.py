"""Build the GitHub stats cards for the profile README as local SVG files.

Writes four files to assets/stats/:
  stats.svg      stars, commits, PRs, issues, contributed-to and a rank ring
  top-langs.svg  most used languages (compact layout)
  streak.svg     total contributions, current streak, longest streak
  activity.svg   contributions per day over the last 31 days

The colours follow the blue-green theme the README used before
(github-readme-stats / streak-stats / activity-graph), with 00b3ff titles.

Data comes from the GitHub GraphQL API (GITHUB_TOKEN). For offline tests,
set STATS_JSON to a file with the same structure that fetch() returns.
"""
import datetime as dt
import json
import math
import os
import pathlib
import urllib.request
from xml.sax.saxutils import escape

USER = "jongwooish"
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "stats"
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif"

BG, BORDER, TITLE, TEXT, ICON = "#040f0f", "#e4e2e2", "#00b3ff", "#0cf574", "#00b3ff"
STREAK_BLUE, STREAK_GOLD = "#2f97c1", "#f5b700"


# ---------------------------------------------------------------- data

def gql(query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {os.environ['GITHUB_TOKEN']}",
                 "Content-Type": "application/json", "User-Agent": USER},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.load(r)
    if body.get("errors"):
        raise SystemExit(f"GraphQL error: {body['errors']}")
    return body["data"]


MAIN = """
query($login: String!) {
  user(login: $login) {
    name
    createdAt
    followers { totalCount }
    pullRequests { totalCount }
    issues { totalCount }
    repositoriesContributedTo(first: 1, contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]) { totalCount }
    contributionsCollection { totalCommitContributions totalPullRequestReviewContributions }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}"""

CAL = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
    }
  }
}"""


def fetch():
    u = gql(MAIN, {"login": USER})["user"]
    created = dt.datetime.fromisoformat(u["createdAt"].replace("Z", "+00:00"))
    now = dt.datetime.now(dt.timezone.utc)
    days = {}
    start = created
    while start < now:
        end = min(start + dt.timedelta(days=365), now)
        cal = gql(CAL, {"login": USER, "from": start.isoformat(), "to": end.isoformat()})
        for w in cal["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                days[d["date"]] = d["contributionCount"]
        start = end
    langs = {}
    for repo in u["repositories"]["nodes"]:
        for e in repo["languages"]["edges"]:
            n = e["node"]["name"]
            langs.setdefault(n, {"size": 0, "color": e["node"]["color"] or "#858585"})
            langs[n]["size"] += e["size"]
    return {
        "name": u["name"] or USER,
        "created": created.date().isoformat(),
        "stars": sum(r["stargazerCount"] for r in u["repositories"]["nodes"]),
        "commits": u["contributionsCollection"]["totalCommitContributions"],
        "reviews": u["contributionsCollection"]["totalPullRequestReviewContributions"],
        "prs": u["pullRequests"]["totalCount"],
        "issues": u["issues"]["totalCount"],
        "contributed": u["repositoriesContributedTo"]["totalCount"],
        "followers": u["followers"]["totalCount"],
        "langs": langs,
        "days": dict(sorted(days.items())),
    }


# ---------------------------------------------------------------- helpers

def svg(w, h, body, border=True):
    stroke = f' stroke="{BORDER}" stroke-opacity="1"' if border else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">\n'
            f'<rect x="0.5" y="0.5" rx="4.5" width="{w - 1}" height="{h - 1}" fill="{BG}"{stroke}/>\n'
            + "\n".join(body) + "\n</svg>\n")


def text(x, y, s, size=14, color=TEXT, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" '
            f'fill="{color}" text-anchor="{anchor}">{escape(str(s))}</text>')


def fmt_date(d, with_year):
    return d.strftime("%b %-d, %Y") if with_year else d.strftime("%b %-d")


def rank(s):
    # Same formula as github-readme-stats (commits counted for the last year).
    exp = lambda x: 1 - 2 ** -x
    logn = lambda x: x / (1 + x)
    parts = [(2, exp(s["commits"] / 250)), (3, exp(s["prs"] / 50)), (1, exp(s["issues"] / 25)),
             (1, exp(s["reviews"] / 2)), (4, logn(s["stars"] / 50)), (1, logn(s["followers"] / 10))]
    r = 1 - sum(w * v for w, v in parts) / sum(w for w, _ in parts)
    levels = ["S", "A+", "A", "A-", "B+", "B", "B-", "C+", "C"]
    for t, lv in zip([1, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100], levels):
        if r * 100 <= t:
            return lv, r * 100
    return "C", r * 100


ICONS = {
    "star": '<path d="M8 1.3l2 4.1 4.5.6-3.3 3.2.8 4.5L8 11.6l-4 2.1.8-4.5L1.5 6l4.5-.6z" stroke="{c}" stroke-width="1.3" stroke-linejoin="round"/>',
    "commit": '<circle cx="8" cy="8" r="6.2" stroke="{c}" stroke-width="1.4"/><path d="M8 4.5V8l2.5 1.6" stroke="{c}" stroke-width="1.4" stroke-linecap="round"/>',
    "pr": '<circle cx="4" cy="3.5" r="1.8" stroke="{c}" stroke-width="1.3"/><circle cx="4" cy="12.5" r="1.8" stroke="{c}" stroke-width="1.3"/><circle cx="12" cy="12.5" r="1.8" stroke="{c}" stroke-width="1.3"/><path d="M4 5.3v5.4M12 10.7V6.5a2 2 0 0 0-2-2H7.5" stroke="{c}" stroke-width="1.3"/>',
    "issue": '<circle cx="8" cy="8" r="6.2" stroke="{c}" stroke-width="1.4"/><circle cx="8" cy="8" r="1.4" fill="{c}"/>',
    "repo": '<path d="M3 2.5h9.5v9H4.5A1.5 1.5 0 0 0 3 13V2.5zM3 13a1.5 1.5 0 0 0 1.5 1.5h8v-3" stroke="{c}" stroke-width="1.3" stroke-linejoin="round"/>',
}


# ---------------------------------------------------------------- cards

def stats_card(s):
    level, pct = rank(s)
    rows = [("star", "Total Stars Earned:", s["stars"]), ("commit", "Total Commits (last year):", s["commits"]),
            ("pr", "Total PRs:", s["prs"]), ("issue", "Total Issues:", s["issues"]),
            ("repo", "Contributed to (last year):", s["contributed"])]
    b = [text(25, 35, f"{s['name']}'s GitHub Stats", 18, TITLE, 600)]
    for i, (ic, label, val) in enumerate(rows):
        y = 70 + i * 22
        b.append(f'<g transform="translate(25,{y - 12})">{ICONS[ic].format(c=ICON)}</g>')
        b.append(text(50, y, label, 14, TEXT, 600))
        b.append(text(245, y, val, 14, TEXT, 600))
    cx, cy, r = 390, 108, 40
    circ = 2 * math.pi * r
    done = circ * (100 - pct) / 100
    b.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" stroke="{TITLE}" stroke-opacity="0.2" stroke-width="6"/>')
    b.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" stroke="{TITLE}" stroke-width="6" stroke-linecap="round" '
             f'stroke-dasharray="{done:.1f} {circ:.1f}" transform="rotate(-90 {cx} {cy})"/>')
    b.append(text(cx, cy + 9, level, 26, TEXT, 800, "middle"))
    return svg(467, 195, b)


def langs_card(s, count=6):
    total = sum(v["size"] for v in s["langs"].values()) or 1
    top = sorted(s["langs"].items(), key=lambda kv: -kv[1]["size"])[:count]
    shown = sum(v["size"] for _, v in top) or 1
    b = [text(25, 35, "Most Used Languages", 18, TITLE, 600),
         '<mask id="bar"><rect x="25" y="55" width="250" height="8" rx="5" fill="white"/></mask>']
    x = 25.0
    for _, v in top:
        w = 250 * v["size"] / shown
        b.append(f'<rect mask="url(#bar)" x="{x:.2f}" y="55" width="{w:.2f}" height="8" fill="{v["color"]}"/>')
        x += w
    for i, (name, v) in enumerate(top):
        col, row = i % 2, i // 2
        gx, gy = 25 + col * 150, 90 + row * 25
        b.append(f'<circle cx="{gx + 5}" cy="{gy - 4}" r="5" fill="{v["color"]}"/>')
        b.append(text(gx + 17, gy, f"{name} {100 * v['size'] / total:.2f}%", 11, TEXT, 400))
    rows = (len(top) + 1) // 2
    return svg(300, 70 + rows * 25 + 15, b)


def streaks(days, today):
    dates = [dt.date.fromisoformat(d) for d in days]
    total = sum(days.values())
    first = dates[0] if dates else today
    longest, cur_len, cur_start = (0, None, None), 0, None
    best = (0, None, None)
    for d in dates:
        if days[d.isoformat()] > 0:
            if cur_len == 0:
                cur_start = d
            cur_len += 1
            if cur_len > best[0]:
                best = (cur_len, cur_start, d)
        else:
            cur_len = 0
    # current streak: ends today, or yesterday if nothing yet today
    end = today if days.get(today.isoformat(), 0) > 0 else today - dt.timedelta(days=1)
    n, d = 0, end
    while days.get(d.isoformat(), 0) > 0:
        n, d = n + 1, d - dt.timedelta(days=1)
    current = (n, d + dt.timedelta(days=1), end) if n else (0, today, today)
    return total, first, current, best


def span(a, b, today):
    if a is None:
        return ""
    yr = a.year != today.year or b.year != today.year
    return fmt_date(a, yr) if a == b else f"{fmt_date(a, yr)} - {fmt_date(b, yr)}"


def streak_card(s, today):
    total, first, cur, best = streaks(s["days"], today)
    b = [f'<line x1="165" y1="28" x2="165" y2="170" stroke="{BORDER}" stroke-width="1"/>',
         f'<line x1="330" y1="28" x2="330" y2="170" stroke="{BORDER}" stroke-width="1"/>']
    # total contributions
    b += [text(82.5, 79, total, 28, STREAK_BLUE, 700, "middle"),
          text(82.5, 115, "Total Contributions", 14, STREAK_BLUE, 400, "middle"),
          text(82.5, 145, f"{fmt_date(first, True)} - Present", 12, TEXT, 400, "middle")]
    # current streak ring with a flame on top
    b += ['<mask id="ring"><rect width="495" height="195" fill="white"/><circle cx="247.5" cy="32" r="13" fill="black"/></mask>',
          f'<circle cx="247.5" cy="71" r="40" mask="url(#ring)" stroke="{STREAK_BLUE}" stroke-width="5"/>',
          f'<path d="M247.5 19c4 4 7 8 7 12.5a7 7 0 0 1-14 0c0-2.6 1.2-4.6 2.8-6.2.2 2 1.2 3.2 2.4 3.6-.6-3.4.4-6.6 1.8-9.9z" '
          f'fill="{STREAK_BLUE}"/>',
          text(247.5, 81, cur[0], 28, STREAK_GOLD, 700, "middle"),
          text(247.5, 140, "Current Streak", 14, STREAK_GOLD, 700, "middle"),
          text(247.5, 165, span(cur[1], cur[2], today), 12, TEXT, 400, "middle")]
    # longest streak
    b += [text(412.5, 79, best[0], 28, STREAK_BLUE, 700, "middle"),
          text(412.5, 115, "Longest Streak", 14, STREAK_BLUE, 400, "middle"),
          text(412.5, 145, span(best[1], best[2], today), 12, TEXT, 400, "middle")]
    return svg(495, 195, b)


def activity_card(s, today, n=31):
    days = [today - dt.timedelta(days=n - 1 - i) for i in range(n)]
    vals = [s["days"].get(d.isoformat(), 0) for d in days]
    W, H, L, R, T, B = 1200, 420, 80, 30, 70, 70
    pw, ph = W - L - R, H - T - B
    top = max(vals) or 1
    step = max(1, math.ceil(top / 5))
    top = step * math.ceil(top / step)
    X = lambda i: L + pw * i / (n - 1)
    Y = lambda v: T + ph * (1 - v / top)
    b = [text(W / 2, 40, f"{s['name']}'s Contribution Graph", 22, TITLE, 600, "middle")]
    for k in range(0, top + 1, step):
        y = Y(k)
        b.append(f'<line x1="{L}" y1="{y:.1f}" x2="{W - R}" y2="{y:.1f}" stroke="{TEXT}" stroke-opacity="0.12"/>')
        b.append(text(L - 12, y + 4, k, 12, TEXT, 400, "end"))
    for i, d in enumerate(days):
        b.append(text(X(i), H - B + 22, d.day, 12, TEXT, 400, "middle"))
    b.append(text(W / 2, H - 18, "Days", 14, TEXT, 600, "middle"))
    b.append(f'<text x="24" y="{T + ph / 2}" font-family="{FONT}" font-size="14" font-weight="600" fill="{TEXT}" '
             f'text-anchor="middle" transform="rotate(-90 24 {T + ph / 2})">Contributions</text>')
    pts = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(vals))
    b.append(f'<polygon points="{X(0):.1f},{Y(0):.1f} {pts} {X(n - 1):.1f},{Y(0):.1f}" fill="{TITLE}" fill-opacity="0.3"/>')
    b.append(f'<polyline points="{pts}" stroke="{TITLE}" stroke-width="2.5" stroke-linejoin="round"/>')
    for i, v in enumerate(vals):
        b.append(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="4" fill="{TEXT}"/>')
    return svg(W, H, b, border=False)


def main():
    src = os.environ.get("STATS_JSON")
    s = json.loads(pathlib.Path(src).read_text()) if src else fetch()
    today = dt.date.fromisoformat(os.environ["STATS_TODAY"]) if os.environ.get("STATS_TODAY") else \
        dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "stats.svg").write_text(stats_card(s))
    (OUT / "top-langs.svg").write_text(langs_card(s))
    (OUT / "streak.svg").write_text(streak_card(s, today))
    (OUT / "activity.svg").write_text(activity_card(s, today))
    print("wrote", ", ".join(p.name for p in sorted(OUT.glob("*.svg"))))


if __name__ == "__main__":
    main()
