"""
Shared bits for the account hand-over scripts (see docs/account-handover.md).

Everything here drives Power Automate / SharePoint as the account that is
signed in to a Chrome profile -- by default a *copy* of the agent's own
profile (~/.bgv-agent/pa-browser*), so the running agent never finds its
profile locked. Nothing here stores a password or a token: the bearer token is
caught from the portal's own requests for the length of one run.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO))

HSKP_SITE = "https://grandtimber.sharepoint.com/sites/GC8HSKP"
TEAM_SITE = "https://grandtimber.sharepoint.com/sites/GC8Team"
INSPECTIONS = "/sites/GC8HSKP/Shared Documents/Office/GC8 Inspections"
ENG_WORKBOOK_ID = "201EC969-8876-4F9F-A872-24711746ED2A"   # Daily Tasks Ops Departments.xlsx (prereg.py)
PORTAL = "https://make.powerautomate.com"
FLOW_API = "https://api.flow.microsoft.com"


def agent_profile() -> str:
    """The agent's signed-in Chrome profile (after a hand-over it may be
    pa-browser-<email>; sharepoint.PROFILE knows which)."""
    import sharepoint
    return sharepoint.PROFILE


@contextmanager
def profile_copy(src=None):
    """A throwaway copy of the signed-in profile, deleted afterwards. The copy
    carries the sign-in cookies (they are tied to this Windows user, so they
    only work on this PC, for this user)."""
    src = src or agent_profile()
    dst = Path(tempfile.mkdtemp(prefix="bgv-pa-"))
    target = dst / "profile"
    subprocess.run(["robocopy", src, str(target), "/E", "/R:0", "/W:0", "/NFL", "/NDL", "/NJH",
                    "/NJS", "/NP", "/XD", "Cache", "Code Cache", "GPUCache", "Service Worker",
                    "ShaderCache", "GrShaderCache", "DawnCache", "Crashpad",
                    "/XF", "Singleton*", "lockfile"], capture_output=True)
    try:
        yield str(target)
    finally:
        # Chrome lets go of its files a moment after it closes; a copy left
        # behind holds the sign-in cookies, so try for a while
        import time
        for _ in range(10):
            shutil.rmtree(dst, ignore_errors=True)
            if not dst.exists():
                break
            time.sleep(2)
        else:
            print(f"  ! couldn't delete the profile copy {dst} -- delete it by hand")


class Portal:
    """One headless Chrome on the profile, on the Power Automate portal, with
    the portal's own token for api.flow.microsoft.com."""

    def __init__(self, profile, headless=True):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self.ctx = self._pw.chromium.launch_persistent_context(
            profile, channel="chrome", headless=headless, viewport={"width": 1500, "height": 950})
        self.page = self.ctx.new_page()
        self.tokens = {}
        self.ctx.on("request", self._sniff)
        self.env = None

    def _sniff(self, r):
        a = r.headers.get("authorization", "")
        if not a.startswith("Bearer"):
            return
        host = r.url.split("/")[2]
        if host == "api.flow.microsoft.com":
            self.tokens.setdefault("flow", a)
        elif host.endswith("environment.api.powerplatform.com"):
            self.tokens.setdefault("envapi", a)
            self.tokens.setdefault("envapi_host", host)

    def open(self, path="/"):
        self.page.goto(PORTAL + path, timeout=120000)
        for _ in range(60):
            if "flow" in self.tokens and self.env:
                break
            u = self.page.url
            if "/environments/" in u:
                self.env = u.split("/environments/")[1].split("/")[0]
            self.page.wait_for_timeout(1000)
        if "flow" not in self.tokens:
            raise RuntimeError("Power Automate didn't sign in -- is the profile signed in?")
        return self

    def api(self, method, url, body=None, token="flow"):
        """fetch() from inside the page, with the portal's token."""
        js = """async ([m, u, b, a]) => {
          const r = await fetch(u, {method: m, headers: {Authorization: a, Accept: "application/json",
                                    "Content-Type": "application/json"}, body: b === null ? undefined : b});
          const t = await r.text();
          let j = null; try { j = JSON.parse(t); } catch (e) {}
          return {status: r.status, json: j, text: j ? null : t.slice(0, 500)};
        }"""
        return self.page.evaluate(js, [method, url, None if body is None else json.dumps(body),
                                       self.tokens[token]])

    def close(self):
        self.ctx.close()
        self._pw.stop()


def sp_page(ctx, site):
    """A page settled on a SharePoint site. A first open bounces through the
    sign-in redirect, and a fetch started mid-bounce dies with "execution
    context was destroyed", so wait until the page is on the site and quiet."""
    pg = ctx.new_page()
    pg.goto(site, timeout=120000)
    host = site.split("/")[2]
    for _ in range(60):
        try:
            pg.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        if host in pg.url and pg.evaluate("document.readyState") == "complete":
            break
        pg.wait_for_timeout(1000)
    return pg


def sp_api(page, method, url, body=None, digest=True, raw=None):
    """SharePoint REST from a page already on that site (cookie auth)."""
    js = """async ([m, u, b, d, raw]) => {
      const site = u.split("/_api/")[0];
      const h = {Accept: "application/json;odata=nometadata"};
      if (d) {
        const c = await fetch(site + "/_api/contextinfo", {method: "POST", headers: h});
        h["X-RequestDigest"] = (await c.json()).FormDigestValue;
      }
      if (b !== null) h["Content-Type"] = "application/json;odata=nometadata";
      const r = await fetch(u, {method: m, headers: h, body: raw !== null ? raw : (b === null ? undefined : b)});
      const t = await r.text();
      let j = null; try { j = JSON.parse(t); } catch (e) {}
      return {status: r.status, json: j, text: j ? null : t.slice(0, 500)};
    }"""
    return page.evaluate(js, [method, url, None if body is None else json.dumps(body), digest, raw])
