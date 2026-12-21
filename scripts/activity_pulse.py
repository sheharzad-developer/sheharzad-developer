#!/usr/bin/env python3
"""Render profile/activity-pulse.svg from real GitHub data.

Reads the public contribution calendar and public repository count for one
user through the GitHub GraphQL API, then draws a weekly activity chart.
Nothing is hardcoded: if the API call fails, the script exits non-zero and
the previously committed SVG is left untouched.

Usage:  GITHUB_TOKEN=... GH_USER=sheharzad-developer python3 scripts/activity_pulse.py profile/activity-pulse.svg
"""
import datetime as dt
import json
import os
import sys
import urllib.request
from html import escape

QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(ownerAffiliations: OWNER, privacy: PUBLIC) { totalCount }
    contributionsCollection {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""

W, H = 1280, 380
PAD_L, PAD_R, TOP, BOTTOM = 56, 56, 150, 320
MONO = "'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace"
SANS = "'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif"


def fetch(login: str, token: str) -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-activity-pulse"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        payload = json.load(r)
    if payload.get("errors") or not payload.get("data", {}).get("user"):
        raise RuntimeError(f"GraphQL error: {payload.get('errors')}")
    return payload["data"]["user"]


def summarise(user: dict) -> dict:
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = [d for w in weeks for d in w["contributionDays"]]
    last = max(dt.date.fromisoformat(d["date"]) for d in days)
    days = [d for d in days if (last - dt.date.fromisoformat(d["date"])).days < 365]
    weekly = [(w["contributionDays"][0]["date"], sum(d["contributionCount"] for d in w["contributionDays"]))
              for w in weeks if w["contributionDays"]]
    weekly = weekly[-52:]
    peak_date, peak = max(weekly, key=lambda x: x[1]) if weekly else ("", 0)
    return {
        "repos": user["repositories"]["totalCount"],
        "active_days": sum(1 for d in days if d["contributionCount"] > 0),
        "total_days": len(days),
        "weekly": weekly,
        "peak": peak,
        "peak_date": peak_date,
    }


def smooth_path(pts):
    """Catmull-Rom to cubic Bezier, for a gentle curve through every point."""
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, min(BOTTOM, p1[1] + (p2[1] - p0[1]) / 6))
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, min(BOTTOM, p2[1] - (p3[1] - p1[1]) / 6))
        d += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    return d


def render(s: dict) -> str:
    weekly = s["weekly"]
    n = max(len(weekly), 2)
    top = max([v for _, v in weekly] + [1])
    span_w = W - PAD_L - PAD_R
    xs = [PAD_L + i * span_w / (n - 1) for i in range(len(weekly))]
    ys = [BOTTOM - (v / top) * (BOTTOM - TOP) for _, v in weekly]
    pts = list(zip(xs, ys)) or [(PAD_L, BOTTOM), (W - PAD_R, BOTTOM)]
    line = smooth_path(pts)
    area = f"{line} L{pts[-1][0]:.1f},{BOTTOM} L{pts[0][0]:.1f},{BOTTOM} Z"
    length = sum(((pts[i + 1][0] - pts[i][0]) ** 2 + (pts[i + 1][1] - pts[i][1]) ** 2) ** 0.5
                 for i in range(len(pts) - 1)) * 1.15 + 50

    # month labels where a new month starts
    labels, last = [], None
    for x, (date, _) in zip(xs, weekly):
        m = date[:7]
        if m != last:
            last = m
            name = dt.date.fromisoformat(date).strftime("%b").upper()
            anchor = "end" if x > W - PAD_R - 30 else "start"
            labels.append(f'<text x="{x:.1f}" y="{BOTTOM + 28}" font-family="{MONO}" font-size="12" '
                          f'letter-spacing="1.5" fill="#475569" text-anchor="{anchor}">{name}</text>')
    labels = labels[1:] if len(labels) > 12 else labels

    grid = "".join(
        f'<line x1="{PAD_L}" y1="{TOP + i * (BOTTOM - TOP) / 3:.1f}" x2="{W - PAD_R}" '
        f'y2="{TOP + i * (BOTTOM - TOP) / 3:.1f}" stroke="#1E293B" stroke-dasharray="3 6"/>' for i in range(3))

    peak_label = ""
    if s["peak_date"]:
        peak_label = dt.date.fromisoformat(s["peak_date"]).strftime("week of %d %b %Y")
    kpis = [("PUBLIC REPOS", f'{s["repos"]}', "on GitHub"),
            ("ACTIVE DAYS", f'{s["active_days"]}', f'of the last {s["total_days"]}'),
            ("PEAK WEEK", f'{s["peak"]}', peak_label)]
    tiles = []
    for i, (k, v, sub) in enumerate(kpis):
        x = W - PAD_R - (3 - i) * 210 + 10
        tiles.append(
            f'<g><rect x="{x}" y="30" width="200" height="86" rx="12" fill="#0E1326" stroke="#1E293B"/>'
            f'<text x="{x + 18}" y="54" font-family="{MONO}" font-size="11" letter-spacing="2" fill="#64748B">{k}</text>'
            f'<text x="{x + 18}" y="88" font-family="{SANS}" font-size="28" font-weight="700" fill="#E2E8F0">{escape(v)}</text>'
            f'<text x="{x + 18}" y="106" font-family="{MONO}" font-size="11" fill="#475569">{escape(sub)}</text></g>')

    lx, ly = pts[-1]
    updated = dt.datetime.now(dt.timezone.utc).strftime("%d %b %Y")
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="t d">
  <title id="t">Activity pulse: weekly GitHub contributions over the last 12 months</title>
  <desc id="d">Line chart of weekly public contributions for the last {len(weekly)} weeks. Public repositories: {s["repos"]}. Active days: {s["active_days"]} of the last {s["total_days"]}. Peak week: {s["peak"]} contributions ({peak_label}). Updated {updated}.</desc>
  <defs>
    <linearGradient id="ln" x1="0" x2="1"><stop offset="0" stop-color="#22D3EE"/><stop offset="1" stop-color="#A78BFA"/></linearGradient>
    <linearGradient id="ar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#22D3EE" stop-opacity=".28"/><stop offset="1" stop-color="#22D3EE" stop-opacity="0"/></linearGradient>
    <clipPath id="c"><rect width="{W}" height="{H}" rx="16"/></clipPath>
    <style>
      .draw {{ stroke-dasharray: {length:.0f}; animation: draw 2.4s cubic-bezier(.6,.1,.2,1) .2s both; }}
      .area {{ animation: fade 1.2s ease 1.2s both; }}
      .ring {{ animation: ring 2s ease-out infinite; transform-origin: {lx:.1f}px {ly:.1f}px; }}
      @keyframes draw {{ from {{ stroke-dashoffset: {length:.0f}; }} to {{ stroke-dashoffset: 0; }} }}
      @keyframes fade {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
      @keyframes ring {{ from {{ transform: scale(1); opacity: .7; }} to {{ transform: scale(3.2); opacity: 0; }} }}
      @media (prefers-reduced-motion: reduce) {{ * {{ animation: none !important; }} }}
    </style>
  </defs>
  <g clip-path="url(#c)">
    <rect width="{W}" height="{H}" fill="#080C18"/>
    <text x="{PAD_L}" y="58" font-family="{MONO}" font-size="13" letter-spacing="3" fill="#64748B">ACTIVITY PULSE <tspan fill="#334155">// LAST 12 MONTHS</tspan></text>
    <text x="{PAD_L}" y="92" font-family="{SANS}" font-size="24" font-weight="700" fill="#E2E8F0">Weekly contributions</text>
    <text x="{PAD_L}" y="116" font-family="{MONO}" font-size="12" fill="#475569">public activity · updated {updated}</text>
    {"".join(tiles)}
    {grid}
    <path class="area" d="{area}" fill="url(#ar)"/>
    <path class="draw" d="{line}" fill="none" stroke="url(#ln)" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>
    <circle class="ring" cx="{lx:.1f}" cy="{ly:.1f}" r="5" fill="none" stroke="#A78BFA" stroke-width="2"/>
    <circle cx="{lx:.1f}" cy="{ly:.1f}" r="5" fill="#A78BFA"/>
    <line x1="{PAD_L}" y1="{BOTTOM}" x2="{W - PAD_R}" y2="{BOTTOM}" stroke="#334155"/>
    {"".join(labels)}
  </g>
  <rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="16" fill="none" stroke="#1E293B"/>
</svg>
'''


def main() -> int:
    out = sys.argv[1] if len(sys.argv) > 1 else "profile/activity-pulse.svg"
    login = os.environ.get("GH_USER") or os.environ.get("GITHUB_REPOSITORY_OWNER")
    token = os.environ.get("GITHUB_TOKEN")
    if not login or not token:
        print("GH_USER and GITHUB_TOKEN are required", file=sys.stderr)
        return 1
    try:
        svg = render(summarise(fetch(login, token)))
    except Exception as exc:  # keep the last good SVG on any failure
        print(f"activity pulse not updated: {exc}", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(svg)
    os.replace(tmp, out)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
