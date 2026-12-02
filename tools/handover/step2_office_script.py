"""
Step 2 of the hand-over: the "ENG sheet update" Office Script, saved in the
signed-in account's OneDrive (Documents/Documents/Office Scripts -- the
library's "Documents" folder), from office_scripts/eng_sheet.ts.

    .venv\\Scripts\\python tools\\handover\\step2_office_script.py [--shots DIR]
        [--cleanup-since 2026-12-02T21:00:00Z]

Safe to run again. At the end it downloads the saved script and checks its
body is eng_sheet.ts -- and replaces it if not, so after any change to
eng_sheet.ts this one command takes it to the flow.

  1. Looks in OneDrive first: if "ENG sheet update.osts" is there, nothing to do.
  2. Otherwise opens Daily Tasks Ops Departments.xlsx in Excel Online,
     Automate > New Script > Create in Code Editor, and hands the editor the
     code as a paste event -- never real keystrokes: the workbook is open for
     the front desk all day, and a stray Ctrl+V would land in a cell. The focus
     is checked to be the editor's own textarea before anything is sent.
  3. Save script. The first save in an account shows "Associated script" with
     "Automatically associate new scripts with the active workbook" ticked --
     it is unticked, so the shared workbook is not changed. Then Rename.
  4. Excel saves every new script as "Script N" the moment it opens; any
     "Script N.osts" created during this run is moved to the OneDrive recycle
     bin (recoverable), so a failed attempt leaves nothing behind.
"""
import argparse
import json
import re
import time
from pathlib import Path

from pa_common import ENG_WORKBOOK_ID, REPO, TEAM_SITE, profile_copy, sp_api, sp_page

NAME = "ENG sheet update"
CODE = (REPO / "office_scripts" / "eng_sheet.ts").read_text(encoding="utf-8")


def shot(pg, d, n):
    if d:
        pg.screenshot(path=str(Path(d) / f"step2_{n}.png"))


def onedrive(ctx):
    """A page on the account's own OneDrive site, and the server-relative
    path of its Office Scripts folder."""
    from pa_common import HSKP_SITE
    pg = sp_page(ctx, HSKP_SITE)
    r = sp_api(pg, "GET", f"{HSKP_SITE}/_api/SP.UserProfiles.PeopleManager/GetMyProperties"
                          "?$select=PersonalUrl", digest=False)
    personal = ((r.get("json") or {}).get("PersonalUrl") or "").rstrip("/")
    if "/personal/" not in personal:
        raise RuntimeError(f"couldn't find this account's OneDrive ({r['status']})")
    site = personal.split("/personal/")[1].split("/")[0]
    base = personal.split("/personal/")[0] + f"/personal/{site}"
    pg.close()
    pg = sp_page(ctx, base + "/_layouts/15/viewlsts.aspx")
    # Excel keeps scripts in the library's "Documents" FOLDER, not its root:
    # Documents/Documents/Office Scripts (as on the old account, CLAUDE.md).
    for cand in (f"/personal/{site}/Documents/Documents/Office Scripts",
                 f"/personal/{site}/Documents/Office Scripts"):
        r = sp_api(pg, "GET", f"{base}/_api/web/GetFolderByServerRelativeUrl('{cand}')/Exists",
                   digest=False)
        if (r.get("json") or {}).get("value"):
            return pg, base, cand
    return pg, base, f"/personal/{site}/Documents/Documents/Office Scripts"


def scripts(pg, base, folder):
    r = sp_api(pg, "GET", f"{base}/_api/web/GetFolderByServerRelativeUrl('{folder}')/Files"
                          "?$select=Name,TimeCreated,ServerRelativeUrl", digest=False)
    return (r.get("json") or {}).get("value", []) if r["status"] == 200 else []


def sync_body(pg, base, folder):
    """The saved script's code is eng_sheet.ts; if not, put it there. The .osts
    is JSON whose `body` is the code (CLAUDE.md: the ENG sheet's cells); the
    rest -- parameterInfo above all -- is kept as Excel wrote it, which holds
    while main(workbook, payload) keeps its signature. Saved over the same
    file, so its id -- the flow's scriptId -- doesn't change. True when the
    OneDrive copy ends up matching."""
    url = f"{base}/_api/web/GetFileByServerRelativeUrl('{folder}/{NAME}.osts')"
    norm = lambda s: s.replace("\r\n", "\n").strip()
    saved = json.loads(pg.evaluate("async (u) => (await fetch(u)).text()", url + "/$value"))
    if norm(saved.get("body") or "") == norm(CODE):
        return True
    before = (sp_api(pg, "GET", url + "?$select=UniqueId", digest=False).get("json") or {}).get("UniqueId")
    saved["body"] = CODE
    r = sp_api(pg, "POST", f"{base}/_api/web/GetFolderByServerRelativeUrl('{folder}')/Files/"
                           f"add(url='{NAME}.osts',overwrite=true)", raw=json.dumps(saved))
    after = (sp_api(pg, "GET", url + "?$select=UniqueId", digest=False).get("json") or {}).get("UniqueId")
    print(f"  replaced the saved code with eng_sheet.ts: HTTP {r['status']}"
          f"{'' if before == after else ' -- the file id CHANGED: run step3_flows.py --replace'}")
    saved = json.loads(pg.evaluate("async (u) => (await fetch(u)).text()", url + "/$value"))
    return norm(saved.get("body") or "") == norm(CODE)


def pane_frame(pg):
    for _ in range(60):
        for f in pg.frames:
            if "onecdn" in f.url or "officescripts" in f.url.lower():
                return f
        pg.wait_for_timeout(1000)
    raise RuntimeError("the Office Scripts pane didn't open")


def create_in_excel(ctx, shots):
    url = f"{TEAM_SITE}/_layouts/15/Doc.aspx?sourcedoc=%7B{ENG_WORKBOOK_ID}%7D&action=edit"
    pg = ctx.new_page()
    pg.goto(url, timeout=120000)
    xl = pg.frame_locator("iframe#WacFrame_Excel_0").first
    xl.get_by_role("tab", name="Automate").click(timeout=120000)
    pg.wait_for_timeout(3000)
    item = xl.get_by_text("Create in Code Editor")
    for _ in range(6):                                   # the split menu sometimes closes at once
        xl.get_by_role("button", name="New Script").first.click()
        pg.wait_for_timeout(1500)
        if item.is_visible():
            item.click()
            break
    else:
        raise RuntimeError("Automate > New Script menu didn't open")
    pane = pane_frame(pg)
    pg.wait_for_timeout(8000)
    w = pane.get_by_role("button", name="Write a script")        # first-time welcome card
    if w.count() and w.first.is_visible():
        w.first.click()
        pg.wait_for_timeout(8000)
    pane.locator(".monaco-editor").first.wait_for(timeout=90000)

    pane.locator(".monaco-editor .view-lines").first.click()
    focus = pane.evaluate("document.activeElement && document.activeElement.tagName + '.' + "
                          "document.activeElement.className")
    if "TEXTAREA" not in str(focus) or "inputarea" not in str(focus):
        raise RuntimeError(f"editor not focused ({focus}) -- stopping before any key is sent")
    pane.locator(".monaco-editor textarea").first.press("Control+a")
    pane.evaluate("""(code) => {
        const ta = document.activeElement, dt = new DataTransfer();
        dt.setData("text/plain", code);
        ta.dispatchEvent(new ClipboardEvent("paste", {clipboardData: dt, bubbles: true, cancelable: true}));
    }""", CODE)
    pg.wait_for_timeout(3000)
    shot(pg, shots, 1)

    pane.get_by_role("button", name="Save script").click()
    pg.wait_for_timeout(4000)
    ok = pane.get_by_role("button", name="OK")
    if ok.count() and ok.first.is_visible():                      # "Associated script", first time only
        box = pane.get_by_role("checkbox", name=re.compile("associate", re.I))
        if box.count() and box.first.is_checked():
            box.first.uncheck()
        again = pane.get_by_role("checkbox", name=re.compile("show me again", re.I))
        if again.count() and not again.first.is_checked():
            again.first.check()
        ok.first.click()
        pg.wait_for_timeout(3000)

    pane.get_by_role("button", name="Rename").click()
    pg.wait_for_timeout(2000)
    box = pane.locator("input:visible").first
    box.wait_for(timeout=15000)
    box.fill(NAME)
    box.press("Enter")
    pg.wait_for_timeout(6000)
    shot(pg, shots, 2)
    pg.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default=None, help="folder for step screenshots")
    ap.add_argument("--cleanup-since", default=None,
                    help="also recycle 'Script N.osts' created since this ISO time (UTC)")
    a = ap.parse_args()
    from playwright.sync_api import sync_playwright
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60))
    since = a.cleanup_since or started
    with profile_copy() as prof, sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(prof, channel="chrome", headless=True,
                                                   viewport={"width": 1600, "height": 1000})
        od, base, folder = onedrive(ctx)
        print("Office Scripts folder:", folder)
        have = {f["Name"] for f in scripts(od, base, folder)}
        try:
            if f"{NAME}.osts" in have:
                print(f"'{NAME}' already in OneDrive -- not creating it again")
            else:
                create_in_excel(ctx, a.shots)
        finally:
            for f in scripts(od, base, folder):                    # leave no "Script N" behind
                if re.fullmatch(r"Script( \d+)?\.osts", f["Name"]) and f["TimeCreated"] >= since:
                    r = sp_api(od, "POST", f"{base}/_api/web/GetFileByServerRelativeUrl("
                                           f"'{f['ServerRelativeUrl']}')/recycle()")
                    print(f"  recycled leftover {f['Name']}: HTTP {r['status']}")
        names = sorted(f["Name"] for f in scripts(od, base, folder))
        print("Office Scripts in OneDrive:", names)
        same = None
        if f"{NAME}.osts" in names:                                # the saved body must be eng_sheet.ts
            same = sync_body(od, base, folder)
            print(f"'{NAME}' body matches office_scripts/eng_sheet.ts: {same}")
        ctx.close()
        if f"{NAME}.osts" not in names:
            raise SystemExit(f"'{NAME}.osts' is not in OneDrive -- see the screenshots")
        if not same:
            raise SystemExit(f"'{NAME}.osts' still differs from eng_sheet.ts after replacing it")


if __name__ == "__main__":
    main()
