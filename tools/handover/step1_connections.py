"""
Step 1 of the hand-over: the Power Automate connections the flows need,
created as the account signed in to the agent's profile.

    .venv\\Scripts\\python tools\\handover\\step1_connections.py

Clicks Power Automate's own Connections > New connection > + > Create for each
connector (the sign-in window closes by itself: the profile is already signed
in), then lists what the account has. Safe to run again: a connector that
already has a Connected connection is skipped.
"""
import sys
from pa_common import Portal, profile_copy

NEEDED = {                      # apiName: what the portal calls it
    "shared_sharepointonline": "SharePoint",
    "shared_office365": "Office 365 Outlook",
    "shared_teams": "Microsoft Teams",
    "shared_excelonlinebusiness": "Excel Online (Business)",
}


def connections(p):
    """{apiName: [(connection name, status)]} for this account -- read from
    the Connections page's own request (its token is scoped to that call)."""
    seen = []

    def grab(r):
        if "/connectivity/connections?" in r.url and r.request.method == "GET" and r.ok:
            try:
                seen.append(r.json())
            except Exception:
                pass
    p.page.on("response", grab)
    p.page.goto(f"https://make.powerautomate.com/environments/{p.env}/connections", timeout=120000)
    for _ in range(30):
        if seen:
            break
        p.page.wait_for_timeout(1000)
    p.page.wait_for_timeout(3000)
    p.page.remove_listener("response", grab)
    out = {}
    for c in [c for page in seen for c in (page.get("value") or [])]:
        api = c["properties"]["apiId"].split("/")[-1]
        st = ",".join(s.get("status", "") for s in c["properties"].get("statuses", []))
        if (c["name"], st) not in out.get(api, []):
            out.setdefault(api, []).append((c["name"], st))
    return out


def create(p, label):
    pg = p.page
    pg.goto(f"https://make.powerautomate.com/environments/{p.env}/connections/available", timeout=120000)
    search = pg.get_by_placeholder("Search")
    search.first.wait_for(timeout=60000)
    search.first.fill(label)
    pg.wait_for_timeout(3000)
    row = pg.get_by_role("row").filter(has=pg.get_by_text(label, exact=True)).first
    row.wait_for(timeout=30000)
    row.get_by_role("button").last.click()
    pg.get_by_role("button", name="Create").first.wait_for(timeout=30000)
    try:
        with p.ctx.expect_page(timeout=20000) as pop_info:
            pg.get_by_role("button", name="Create").first.click()
        pop = pop_info.value
        for _ in range(60):                       # sign-in window: pick the account if asked
            if pop.is_closed():
                break
            tiles = pop.locator("[data-test-id], .table[role=button], div[role=listitem]")
            try:
                if tiles.count():
                    tiles.first.click(timeout=2000)
            except Exception:
                pass
            pop.wait_for_timeout(1000)
    except Exception:
        pass                                       # some connectors sign in without a window
    pg.wait_for_timeout(8000)


def dedupe(p, have):
    """Delete extra connections of the same connector (keeps one), through
    the Connections page's own row menu > Delete."""
    pg = p.page
    extra = {api: len(v) - 1 for api, v in have.items() if api in NEEDED and len(v) > 1}
    for api, n in extra.items():
        label = NEEDED[api]
        for _ in range(n):
            pg.goto(f"https://make.powerautomate.com/environments/{p.env}/connections", timeout=120000)
            # rows read "<account>\n<connector>\xa0\n<when>\nConnected", newest first
            row = pg.get_by_role("row").filter(has_text=label).first
            row.wait_for(timeout=60000)
            row.get_by_role("button", name="Connection context menu").click()
            pg.get_by_role("menuitem", name="Delete").click()
            pg.get_by_role("button", name="Delete").last.click()   # confirm
            pg.wait_for_timeout(5000)
            print(f"  {label}: deleted one duplicate")


def main():
    with profile_copy() as prof:
        p = Portal(prof).open("/connections")
        try:
            p.page.wait_for_timeout(5000)
            have = connections(p)
            for api, label in NEEDED.items():
                ok = [n for n, st in have.get(api, []) if "Connected" in st]
                if ok:
                    print(f"  {label}: already connected ({ok[0]})")
                    continue
                print(f"  {label}: creating ...")
                create(p, label)
            have = connections(p)
            dedupe(p, have)
            have = connections(p)
            for api, label in NEEDED.items():
                print(f"{label:26} {have.get(api) or 'MISSING'}")
            missing = [l for a, l in NEEDED.items()
                       if not any("Connected" in st for _, st in have.get(a, []))]
            if missing:
                sys.exit(f"Not connected: {missing} -- create them by hand on the Connections page.")
        finally:
            p.close()


if __name__ == "__main__":
    main()
