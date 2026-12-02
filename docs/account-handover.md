# Moving the app to a new work login

The office PC (GC8HSKP26-03) runs the agent under one person's Windows and
Microsoft 365 login. When that login changes, everything tied to the old one
stops quietly. This is the order that worked on 2 Dec 2026 (hvardan → hariu),
with a script for every part that can be scripted.

Time: about an hour, most of it waiting for OneDrive and a restart.

## What belongs to the login

| thing | where it lives | moved by |
|---|---|---|
| repo, `.venv`, secrets, Startup shortcut | the Windows profile | `tools/handover/setup_pc.ps1` |
| HotSOS login | Credential Manager "BGV HotSOS" + `~/.bgv-agent/agent.json` | `setup_pc.ps1` (asks for it) |
| OneDrive sync of GC8 Inspections and Schedules | the Windows profile | you: SharePoint > Sync |
| Microsoft 365 sign-in for the agent | Chrome profile `~/.bgv-agent/pa-browser` | `setup_pc.ps1` opens it; you sign in |
| Power Automate connections | the M365 account | `step1_connections.py` |
| the "ENG sheet update" Office Script | the account's OneDrive | `step2_office_script.py` |
| the flows: Arrival Report, ENG sheet, App Alerts, Teams notes ×3 | the M365 account | `step3_flows.py` |
| the app's Teams addresses (`teams_webhooks`) | Supabase | `step3_flows.py`, or the Admin page |
| the 5 AM Housekeeping Dashboard e-mail | SSRS subscription | `ssrs_subscription.ps1` |
| the backup PC's HotSOS login | that PC's Credential Manager | Admin page > Service Passwords |

Not tied to a login: Supabase, Streamlit Cloud, GitHub and its watchdog. They need nothing.

## A. The office PC

Signed in to Windows as the **new** account:

```powershell
powershell -ExecutionPolicy Bypass -File tools\handover\setup_pc.ps1
```

On a fresh PC there is no repo yet: download that one file from GitHub and run it. It clones the repo.

The script stops for these:
- **Supabase URL and key.** Copy them from Streamlit Cloud > the app > Settings > Secrets.
- **OneDrive sync.** Sign in to OneDrive as the new account, then open GC8HSKP > Documents > Office. Press **Sync** on `GC8 Inspections` and again on `Schedules`. The synced folders appear as `C:\Users\<you>\Breckenridge Grand Vacations\ENG & RQS - GC8 Inspections` and `...\ENG & RQS - Schedules`. Wait until both have finished syncing, then run the script again.
- **HotSOS username and password.** The password is typed into the window and stored in Credential Manager. It is never written to a file.
- **Microsoft 365 sign-in.** A Chrome window opens. Sign in, tick "stay signed in", and close the window.

Then **restart the PC**. This also ends any session the old account still has open; on 2 Dec that session's agent was still running and failing. After signing in, wait a minute. Windows starts the agent about a minute after sign-in. If you start it by hand as well, two agents run.

To check it worked, look at these in Supabase `app_settings`:
- `hotsos_agent_heartbeat` is less than 2 minutes old;
- `hotsos_status_sync` is fresh;
- `~/.bgv-agent/agent.log` has no errors.

## B. Power Automate and the Office Script

These steps drive Power Automate and Excel Online as the account signed in to the agent's Chrome profile. Each works on a throwaway copy of that profile, so the running agent is never disturbed. Every step can be run again safely. Run them in this order:

```powershell
.venv\Scripts\python tools\handover\step1_connections.py
.venv\Scripts\python tools\handover\step2_office_script.py
.venv\Scripts\python tools\handover\step3_flows.py --test
```

1. **Connections.** One each for SharePoint, Office 365 Outlook, Microsoft Teams and Excel Online (Business). The step clicks Power Automate's own Connections > New connection. It skips a connector that is already connected and deletes duplicates.
2. **Office Script.** The step opens Daily Tasks Ops Departments.xlsx in Excel Online. It goes to Automate > New Script and hands the editor `office_scripts/eng_sheet.ts`, then saves the script as "ENG sheet update". At the end it downloads the saved script and checks that it matches the file; if it doesn't, it replaces the saved code with the file's. That makes step 2 also the way to send any later change to `eng_sheet.ts` to the flow.
   - The code goes in as a paste event, never as keystrokes. The workbook is open at the front desk all day.
   - The "associate with this workbook" option is unticked.
   - Excel saves every new script as "Script N"; any it leaves behind are moved to the OneDrive recycle bin.
   - Add `--shots <folder>` to get screenshots of each stage.
3. **Flows.** All of them are created through the Flow API. A temporary flow first runs the connectors' own lookups (the Teams chats, the script's ID, the folder IDs) and is then deleted. Then the step:
   - creates any missing flow (a flow that already exists by name is left alone unless you pass `--replace`, which updates every flow, or `--replace "<flow name>"` for just that one);
   - stores each Teams flow's address in the app. The old address stays in its history, so the Admin page's **Undo last change** can put it back.

   With `--test` it also checks three of the flows end to end:
   - **TEST chat:** a test card to you;
   - **ENG:** a `{"repair_only": true}` file, so the script only finds its tab;
   - **App Alerts:** a test alert, so one e-mail reaches you.

| flow | trigger | does |
|---|---|---|
| Save Arrival Report to SharePoint | e-mail in the Inbox with "Arrival" in the subject | saves the HTML body as `Arrival Reports/<subject>.txt` |
| BGV ENG sheet update | new file in `App Outbox` (checked every minute) | runs "ENG sheet update" on the Daily Tasks workbook with the file's text |
| BGV App Alerts e-mail | new file in `App Alerts` other than `heartbeat.txt` (checked every 3 min) | e-mails the file to the account |
| BGV Teams notes - GC8 AM Houseperson | the app's webhook call | posts the card in "GC8 AM Houseperson 7am -3pm" |
| BGV Teams notes - GC8 Housekeeping | the app's webhook call | posts the card in "GC8 - Housekeeping" |
| BGV Teams notes - Daily Report | the app's webhook call | posts the 8 AM and 4:15 PM cards in "Daily Report 📊" |
| BGV Teams notes - TEST to Hari | the app's webhook call | the Flow bot posts the card to the account itself |

The new account must already be a member of the three group chats. If it isn't, step 3 says so. Ask someone in the chat to add the account, then run step 3 again.

The Arrival flow isn't tested on purpose: a test e-mail would land in Arrival Reports, which is where the 5 AM build looks. It runs on the front desk's next e-mail (about 22:30–23:00). If it doesn't, the agent fetches the report from Outlook itself (`arrival_mail.py`), and the file name ends "(from Outlook)".

## C. The rest

- **SSRS 5 AM e-mail.** This needs the office network:
  ```powershell
  powershell -ExecutionPolicy Bypass -File tools\handover\ssrs_subscription.ps1
  ```
  The server sends only to the owner's own alias.
- **Backup PC.** On the Admin page, go to Service Passwords > HotSOS and enter the new login. It is sealed to each PC, and the backup PC applies it the next time it polls. That PC's Microsoft 365 sign-in is its own (`signin_sharepoint.bat` on that PC).
- **The old account's flows.** When an account is deleted its flows are orphaned, not deleted. Their webhook addresses still answer 202, but the flows can't post. The app no longer calls them after step 3. An environment admin (IT) can delete them.

## What bit on 2 Dec

- **OR-Tools wouldn't load.** The VC++ redistributable needs admin. `setup_pc.ps1` copies msvc-runtime's DLLs into `ortools\.libs` instead. Copy only those: other packages' hashed `msvcp140-<hash>.dll` files break it.
- **The Startup shortcut is the auto-start.** Task Scheduler needs admin.
- **The scripts work on a copy of the agent's Chrome profile.** Two Chromes can't share one profile, and the agent keeps its copy open.
- **Listing connections.** The token for the Power Automate API is refused (401) by the environment API that lists connections. Step 1 reads the Connections page's own answer instead. A broken listing once made the script create duplicates; step 1 now deletes them.
- **Where OneDrive keeps scripts.** It's `Documents/Documents/Office Scripts`: the "Documents" folder inside the Documents library, not the library's root.
- **Saving a script.** The first save shows an "Associated script" dialog, and Rename fails until it is closed.
- **The Teams webhook trigger.** It is kind `TeamsWebhook` (a standard trigger), copied from the gallery template's own definition. Kind `Http` needs a premium licence.
- **SharePoint pages bounce through sign-in.** Wait for the page to settle (`pa_common.sp_page`), or reads fail with "execution context was destroyed".
- **A trigger condition runs on every check.** It is also evaluated on a check that found no new file, and the flow starts if it comes out true. The App Alerts condition "the name isn't heartbeat.txt" was true when there was no name at all, so every 3-minute check started an empty run that failed. The condition now treats a missing name as heartbeat.txt. To update one flow without touching the others: `step3_flows.py --replace "BGV App Alerts e-mail"`.
