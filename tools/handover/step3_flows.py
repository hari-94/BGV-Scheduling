"""
Step 3 of the hand-over: the Power Automate flows, created through the Flow
API as the account signed in to the agent's profile, on step 1's connections.

    .venv\\Scripts\\python tools\\handover\\step3_flows.py [--replace [FLOW ...]] [--test]

  Save Arrival Report to SharePoint   Inbox e-mail with "Arrival" in the subject
                                      -> GC8 Inspections/Arrival Reports/<subject>.txt
                                      (the HTML body, as the old flow saved it)
  BGV ENG sheet update                new file in GC8 Inspections/App Outbox -> the
                                      "ENG sheet update" Office Script (step 2) on
                                      Daily Tasks Ops Departments.xlsx, payload = the
                                      file's text
  BGV App Alerts e-mail               new file in GC8 Inspections/App Alerts (not
                                      heartbeat.txt) -> e-mail to this account
  BGV Teams notes - ...               the "Send webhook alerts to a chat" template's
                                      own definition, one per chat; each address is
                                      stored for the app (teams_notes.set_webhook)

What can't be typed in is looked up first by a temporary flow that runs the
connectors' own lookups once (Teams chats, the Office Script's id, the
SharePoint folder ids) and is deleted again. A flow that already exists by
name is left alone unless --replace.

--test proves each one end to end without touching anything the team uses:
  * ENG: a file {"repair_only": true} in App Outbox -- the script only finds
    the Runner Report tab and logs it; the file is recycled afterwards;
  * App Alerts: a test alert file -> one e-mail to this account; recycled;
  * Teams: a test card to the TEST chat (Flow bot -> this account) only. The
    team chats get their next card at 7:30; a test there would go to the team;
  * Arrival: not sent -- a test e-mail would land in Arrival Reports, where the
    5 AM build looks. It runs on the front desk's next e-mail (about 22:30-23:00),
    with arrival_mail.py's Outlook fetch as the net.
"""
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request

from pa_common import FLOW_API, HSKP_SITE, INSPECTIONS, TEAM_SITE, ENG_WORKBOOK_ID, Portal, \
    profile_copy, sp_api, sp_page
import step1_connections as s1

API = "/providers/Microsoft.PowerApps/apis/"
AUTH = "@parameters('$authentication')"
SCHEMA = "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#"
FOLDER = INSPECTIONS.split("/sites/GC8HSKP")[1]          # "/Shared Documents/Office/GC8 Inspections"
SCRIPT_NAME = "ENG sheet update"
LOOKUP = "BGV hand-over lookup (temporary)"
BY = "account hand-over script"

ARRIVAL = "Save Arrival Report to SharePoint"
ENG = "BGV ENG sheet update"
ALERTS = "BGV App Alerts e-mail"
TEAMS = {   # the app's chat key: (flow name, chat topic -- None is the Flow bot's chat with this account)
    "houseperson": ("BGV Teams notes - GC8 AM Houseperson", "GC8 AM Houseperson 7am -3pm"),
    "housekeeping": ("BGV Teams notes - GC8 Housekeeping", "GC8 - Housekeeping"),
    "test": ("BGV Teams notes - TEST to Hari", None),
    "daily_report": ("BGV Teams notes - Daily Report", "Daily Report 📊"),   # daily_report.py
}


# ── building blocks ──────────────────────────────────────────────────────────
def op(api, operation, params, run_after=None, **extra):
    a = {"type": "OpenApiConnection",
         "inputs": {"host": {"connectionName": api, "operationId": operation, "apiId": API + api},
                    "parameters": params, "authentication": AUTH},
         "runAfter": run_after or {}}
    a.update(extra)
    return a


def definition(triggers, actions):
    return {"$schema": SCHEMA, "contentVersion": "1.0.0.0",
            "parameters": {"$connections": {"defaultValue": {}, "type": "Object"},
                           "$authentication": {"defaultValue": {}, "type": "SecureObject"}},
            "triggers": triggers, "actions": actions, "outputs": {}}


def webhook_trigger():
    """The template's own trigger ("When a Teams webhook request is received"):
    kind TeamsWebhook is a standard trigger; kind Http would need premium."""
    return {"manual": {"type": "Request", "kind": "TeamsWebhook", "metadata": {},
                       "inputs": {"triggerAuthenticationType": "All", "schema": {
                           "type": "object", "properties": {
                               "type": {"type": "string"},
                               "attachments": {"type": "array", "items": {"type": "object"}}}}}}}


def file_trigger(folder_id, folder_path, every_min, conditions=None):
    t = {"type": "OpenApiConnection", "recurrence": {"interval": every_min, "frequency": "Minute"},
         "inputs": {"host": {"connectionName": "shared_sharepointonline", "operationId": "OnNewFile",
                             "apiId": API + "shared_sharepointonline"},
                    "parameters": {"dataset": HSKP_SITE, "folderId": folder_id, "inferContentType": False},
                    "authentication": AUTH},
         "metadata": {folder_id: folder_path}}
    if conditions:
        t["conditions"] = [{"expression": c} for c in conditions]
    return t


FILE_TEXT = "base64ToString(triggerBody()?['$content'])"     # inferContentType off: always base64


def safe_name(expr):
    """A file name SharePoint takes: : / \\ ? * " < > | become _ (the old
    flow's "Re_ Arrivals 11.30.txt" is a "Re: ..." subject)."""
    for ch in (":", "/", "\\", "?", "*", '"', "<", ">", "|"):
        expr = f"replace({expr}, '{ch}', '_')"
    return f"trim({expr})"


# ── the flows ────────────────────────────────────────────────────────────────
def arrival_flow():
    return definition(
        {"When_a_new_email_arrives_(V3)": {
            "type": "OpenApiConnectionNotification",
            "splitOn": "@triggerOutputs()?['body/value']",
            "inputs": {"host": {"connectionName": "shared_office365", "operationId": "OnNewEmailV3",
                                "apiId": API + "shared_office365"},
                       "parameters": {"folderPath": "Inbox", "subjectFilter": "Arrival", "importance": "Any",
                                      "fetchOnlyWithAttachment": False, "includeAttachments": False},
                       "authentication": AUTH}}},
        {"Create_file": op("shared_sharepointonline", "CreateFile", {
            "dataset": HSKP_SITE,
            "folderPath": f"{FOLDER}/Arrival Reports",
            "name": "@{" + safe_name("triggerOutputs()?['body/subject']") + "}.txt",
            "body": "@triggerOutputs()?['body/body']"})})


def eng_flow(look, wb):
    return definition(
        {"When_a_file_is_created_in_App_Outbox": file_trigger(look["outbox"], f"{FOLDER}/App Outbox", 1)},
        {"Run_script": op("shared_excelonlinebusiness", "RunScriptProd", {
            "source": wb["source"], "drive": wb["drive"], "file": wb["file"],
            "scriptId": look["script"],
            "ScriptParameters/payload": "@{" + FILE_TEXT + "}"})})


def alerts_flow(look, email):
    text = f"replace(replace(replace({FILE_TEXT}, '&', '&amp;'), '<', '&lt;'), '>', '&gt;')"
    return definition(
        # A condition is also checked on a poll that found nothing (HTTP 202, no
        # headers), and fires the flow when true: "name isn't heartbeat.txt" was
        # true for a missing name, so every poll ran it empty and failed (2 Dec).
        # A missing name counts as heartbeat.txt here, so it is skipped.
        {"When_a_file_is_created_in_App_Alerts": file_trigger(
            look["alerts"], f"{FOLDER}/App Alerts", 3,
            ["@not(equals(coalesce(triggerOutputs()?['headers']?['x-ms-file-name'], 'heartbeat.txt'), "
             "'heartbeat.txt'))"])},
        {"Send_an_email_(V2)": op("shared_office365", "SendEmailV2", {
            "emailMessage/To": email,
            "emailMessage/Subject": "@{replace(triggerOutputs()?['headers']?['x-ms-file-name'], '.txt', '')}",
            "emailMessage/Body": '<div style="font-family:Segoe UI,Arial,sans-serif;white-space:pre-wrap">'
                                 "@{" + text + "}</div>",
            "emailMessage/Importance": "Normal"})})


def teams_flow(location, recipient):
    """The "Send webhook alerts to a chat" template (34ac6c11...), as the
    gallery has it, with the chat filled in."""
    def post(body):
        return op("shared_teams", "PostCardToConversation", {
            "poster": "Flow bot", "location": location,
            "body/recipient": recipient, "body/messageBody": body})
    actions = {
        "Initialize_variable_(Body)": {"type": "InitializeVariable", "runAfter": {}, "inputs": {
            "variables": [{"name": "Body", "type": "object", "value": "@triggerBody()"}]}},
        "Initialize_variable_(Attachments)": {"type": "InitializeVariable",
                                              "runAfter": {"Initialize_variable_(Body)": ["Succeeded"]},
                                              "inputs": {"variables": [{"name": "Attachments", "type": "object",
                                                                        "value": {}}]}},
        "Attachments_is_null": {
            "type": "If", "runAfter": {"Initialize_variable_(Attachments)": ["Succeeded"]},
            "expression": {"and": [{"equals": ["@equals(variables('Body')?['Attachments'] , null)", True]}]},
            "actions": {"Post_card_in_a_chat_or_channel_1": post("@string(variables('Body'))")},
            "else": {"actions": {"For_each": {
                "type": "Foreach", "foreach": "@triggerOutputs()?['body']?['attachments']",
                "actions": {"Post_card_in_a_chat_or_channel": post("@item()?['content']")}}}}},
    }
    return definition(webhook_trigger(), actions)


# ── Flow API ─────────────────────────────────────────────────────────────────
def flows_url(p, tail=""):
    return f"{FLOW_API}/providers/Microsoft.ProcessSimple/environments/{p.env}/flows{tail}"


def q(url):
    return url + ("&" if "?" in url else "?") + "api-version=2016-11-01"


def check(r, what):
    if r["status"] >= 300:
        raise RuntimeError(f"{what}: HTTP {r['status']} {json.dumps(r.get('json'))[:600] if r.get('json') else r.get('text')}")
    return r.get("json") or {}


def my_flows(p):
    out, url = {}, q(flows_url(p))
    while url:
        j = check(p.api("GET", url), "list flows")
        for f in j.get("value", []):
            out.setdefault(f["properties"]["displayName"], []).append(f["name"])
        url = j.get("nextLink")
    return out


def refs(conns, apis):
    return {a: {"connectionName": conns[a], "source": "Embedded", "id": API + a, "tier": "NotSpecified"}
            for a in apis}


def put_flow(p, name, dfn, conns, existing=None):
    apis = sorted({a["inputs"]["host"]["connectionName"] for a in _ops(dfn)})
    body = {"properties": {"displayName": name, "definition": dfn,
                           "connectionReferences": refs(conns, apis), "state": "Started"}}
    if existing:
        check(p.api("PATCH", q(flows_url(p, f"/{existing}")), body), f"update '{name}'")
        return existing
    return check(p.api("POST", q(flows_url(p)), body), f"create '{name}'")["name"]


def _ops(dfn):
    """Every connector call in a definition, triggers and nested actions too."""
    def walk(acts):
        for a in (acts or {}).values():
            if "host" in (a.get("inputs") or {}):
                yield a
            yield from walk(a.get("actions"))
            yield from walk((a.get("else") or {}).get("actions"))
    yield from walk(dfn["triggers"])
    yield from walk(dfn["actions"])


def callback(p, fid):
    j = check(p.api("POST", q(flows_url(p, f"/{fid}/triggers/manual/listCallbackUrl"))), "callback url")
    return (j.get("response") or {}).get("value") or j.get("value")


def runs(p, fid):
    return check(p.api("GET", q(flows_url(p, f"/{fid}/runs"))), "runs").get("value", [])


def wait_run(p, fid, since, minutes):
    """The first run started after `since` (ISO), once finished, or None."""
    end = time.time() + minutes * 60
    while time.time() < end:
        for r in runs(p, fid):
            pr = r["properties"]
            if pr.get("startTime", "") >= since and pr.get("status") not in ("Running", "Waiting"):
                return r
        p.page.wait_for_timeout(15000)
    return None


def run_actions(p, fid, run):
    """{action: (status, outputs body)} -- outputs read from their own SAS link."""
    out = {}
    j = check(p.api("GET", q(flows_url(p, f"/{fid}/runs/{run}/actions"))), "run actions")
    for a in j.get("value", []):
        pr, body = a["properties"], None
        link = (pr.get("outputsLink") or {}).get("uri")
        if link:
            with urllib.request.urlopen(link, timeout=60) as resp:
                body = json.loads(resp.read().decode("utf-8", "replace")).get("body")
        out[a["name"]] = (pr.get("status"), body, pr.get("error"))
    return out


def post_json(url, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status


# ── what can't be typed in ───────────────────────────────────────────────────
def account(sp):
    j = sp_api(sp, "GET", f"{HSKP_SITE}/_api/SP.UserProfiles.PeopleManager/GetMyProperties"
                          "?$select=Email,UserProfileProperties", digest=False).get("json") or {}
    if not j.get("Email"):
        raise RuntimeError("couldn't read this account's e-mail address")
    return j["Email"]


def workbook(sp):
    """Location / library / file of Daily Tasks Ops Departments.xlsx as the
    Excel connector takes them (Graph ids, from SharePoint's own v2.0 API)."""
    f = check(sp_api(sp, "GET", f"{TEAM_SITE}/_api/web/GetFileById('{ENG_WORKBOOK_ID}')"
                                "?$select=ServerRelativeUrl", digest=False), "workbook")
    drive = check(sp_api(sp, "GET", f"{TEAM_SITE}/_api/v2.0/drive?$select=id,webUrl", digest=False), "drive")
    lib = "/" + urllib.parse.unquote(drive["webUrl"]).split("/", 3)[3]      # /sites/GC8Team/Shared Documents
    rel = f["ServerRelativeUrl"][len(lib):]
    item = check(sp_api(sp, "GET", f"{TEAM_SITE}/_api/v2.0/drive/root:{urllib.parse.quote(rel)}?$select=id,name",
                        digest=False), "workbook item")
    site = check(sp_api(sp, "GET", f"{TEAM_SITE}/_api/site?$select=Id", digest=False), "site id")["Id"]
    web = check(sp_api(sp, "GET", f"{TEAM_SITE}/_api/web?$select=Id", digest=False), "web id")["Id"]
    host = TEAM_SITE.split("/")[2]
    return {"source": f"sites/{host},{site},{web}",         # the Location dropdown's own form
            "drive": drive["id"], "file": item["id"], "name": item["name"]}


def lookup(p, conns):
    """Run the connectors' own lookups once, in a throwaway flow."""
    for fid in my_flows(p).get(LOOKUP, []):
        p.api("DELETE", q(flows_url(p, f"/{fid}")))
    acts = {
        "Chats": op("shared_teams", "GetChats", {"chatType": "group", "topic": "all"}),
        "Locations": op("shared_teams", "GetMessageLocations", {"messageType": "ParentMessage", "poster": "Flow bot"}),
        "Scripts": op("shared_excelonlinebusiness", "GetScripts", {}),
        "Sources": op("shared_excelonlinebusiness", "GetSources", {}),
    }
    for key, sub in (("Outbox", "App Outbox"), ("Alerts", "App Alerts"), ("Arrivals", "Arrival Reports")):
        acts[key] = op("shared_sharepointonline", "GetFolderMetadataByPath",
                       {"dataset": HSKP_SITE, "path": f"{FOLDER}/{sub}"})
    fid = put_flow(p, LOOKUP, definition(webhook_trigger(), acts), conns)
    try:
        since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 5))
        post_json(callback(p, fid), {"type": "message", "attachments": []})
        run = wait_run(p, fid, since, 4)
        if not run:
            raise RuntimeError("the lookup flow didn't finish in 4 minutes")
        res = run_actions(p, fid, run["name"])
    finally:
        p.api("DELETE", q(flows_url(p, f"/{fid}")))
    bad = {k: (st, err) for k, (st, _, err) in res.items() if st != "Succeeded"}
    if bad:
        raise RuntimeError(f"lookups failed: {json.dumps(bad)[:800]}")
    b = {k: v[1] for k, v in res.items()}

    def vals(x):                                   # some answer {"value": [...]}, some a bare list
        return x if isinstance(x, list) else (x or {}).get("value", [])
    scripts = [s for s in vals(b["Scripts"]) if s.get("name") == SCRIPT_NAME]
    if not scripts:
        raise RuntimeError(f"no '{SCRIPT_NAME}' script for this account -- run step 2 first "
                           f"(scripts seen: {[s.get('name') for s in vals(b['Scripts'])]})")
    return {
        "chats": {(c.get("topic") or "").strip(): c["id"] for c in vals(b["Chats"])},
        "locations": [l.get("id") for l in vals(b["Locations"])],
        "script": scripts[0]["id"],
        "sources": vals(b["Sources"]),
        "outbox": b["Outbox"]["Id"], "alerts": b["Alerts"]["Id"], "arrivals": b["Arrivals"]["Id"],
    }


# ── tests ────────────────────────────────────────────────────────────────────
def drop_file(sp, sub, name, text):
    url = (f"{HSKP_SITE}/_api/web/GetFolderByServerRelativeUrl('{INSPECTIONS}/{sub}')/Files/"
           f"add(url='{name}',overwrite=true)")
    check(sp_api(sp, "POST", url, raw=text), f"upload {sub}/{name}")


def recycle_file(sp, sub, name):
    sp_api(sp, "POST", f"{HSKP_SITE}/_api/web/GetFileByServerRelativeUrl("
                       f"'{INSPECTIONS}/{sub}/{name}')/recycle()")


def test_file_flow(p, sp, fid, sub, name, text, minutes):
    since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 5))
    drop_file(sp, sub, name, text)
    try:
        run = wait_run(p, fid, since, minutes)
    finally:
        recycle_file(sp, sub, name)
    if not run:
        return f"no run within {minutes} min"
    acts = run_actions(p, fid, run["name"])
    return run["properties"]["status"] + " " + json.dumps(
        {k: (st, (body or {}).get("logs") if isinstance(body, dict) else None, err)
         for k, (st, body, err) in acts.items()})[:700]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replace", nargs="*", default=None, metavar="FLOW",
                    help="update flows that already exist: the ones named, or all if none are named")
    ap.add_argument("--test", action="store_true", help="prove ENG, App Alerts and the TEST chat end to end")
    a = ap.parse_args()
    import db
    import teams_notes
    with profile_copy() as prof:
        p = Portal(prof).open("/")
        try:
            have = s1.connections(p)
            conns = {}
            for api in s1.NEEDED:
                ok = [n for n, st in have.get(api, []) if "Connected" in st]
                if not ok:
                    sys.exit(f"{s1.NEEDED[api]} isn't connected -- run step1_connections.py first")
                conns[api] = ok[0]
            sp = sp_page(p.ctx, HSKP_SITE)
            email = account(sp)
            wb = workbook(sp)
            print(f"workbook: {wb['name']}")
            look = lookup(p, conns)
            print(f"script: found · folders: found · {len(look['chats'])} group chats · "
                  f"post locations {look['locations']} · workbook site listed by Excel: "
                  f"{any(s.get('id') == wb['source'] for s in look['sources'])}")

            flows = my_flows(p)
            made = {}

            def ensure(name, dfn):
                ids = flows.get(name, [])
                replace = a.replace is not None and (not a.replace or name in a.replace)
                if ids and not replace:
                    print(f"  {name}: already there -- left alone (--replace to update)")
                    made[name] = ids[0]
                    return
                made[name] = put_flow(p, name, dfn, conns, ids[0] if ids else None)
                print(f"  {name}: {'updated' if ids else 'created'}")

            ensure(ARRIVAL, arrival_flow())
            ensure(ENG, eng_flow(look, wb))
            ensure(ALERTS, alerts_flow(look, email))
            flowbot = next((l for l in look["locations"] if "flow bot" in (l or "").lower()), "Chat with Flow bot")
            def chat_id(topic):
                """A chat by its name, forgiving case, spacing and emoji
                ("Daily Report 📊" typed as "Daily report")."""
                key = lambda s: "".join(ch for ch in s.lower() if ch.isalnum())
                return next((cid for t, cid in look["chats"].items() if key(t) == key(topic)), None)

            for chat, (name, topic) in TEAMS.items():
                if topic is None:
                    ensure(name, teams_flow(flowbot, email))
                elif chat_id(topic):
                    ensure(name, teams_flow("Group chat", chat_id(topic)))
                else:
                    print(f"  {name}: this account isn't in the chat '{topic}' -- ask someone in it to add "
                          "this account, then run again")
                    continue
                url = callback(p, made[name])
                if (db._load_key(teams_notes.WEBHOOKS_KEY) or {}).get(chat) != url:
                    teams_notes.set_webhook(chat, url, BY, name)
                    print(f"    the app's '{chat}' address -> {teams_notes.mask(url)}")

            if a.test:
                print("tests:")
                print("  TEST chat card:", teams_notes.send_test("test", BY)[0])
                r = wait_run(p, made[TEAMS["test"][0]], time.strftime("%Y-%m-%dT%H:%M:%S",
                             time.gmtime(time.time() - 120)), 3)
                print("   ", r and r["properties"]["status"])
                print("  ENG:", test_file_flow(p, sp, made[ENG], "App Outbox", "handover-test repair_only.txt",
                                               json.dumps({"repair_only": True}), 6))
                print("  App Alerts:", test_file_flow(
                    p, sp, made[ALERTS], "App Alerts", "BGV alert hand-over test.txt",
                    "Test from the account hand-over: new files in App Alerts are e-mailed to you. "
                    "Nothing needs doing.\n", 8))
            print("flows:", {n: f for n, f in sorted(made.items())})
        finally:
            p.close()


if __name__ == "__main__":
    main()
